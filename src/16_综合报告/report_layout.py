"""Shared offline layout for the calculation reports."""
from html import escape
import os
from urllib.parse import quote


DIMENSIONS = [
    ('loa_m', '总长 LOA'), ('lbp_m', '垂线间长 LBP'), ('beam_m', '型宽 B'),
    ('depth_m', '型深 D'), ('design_draft_m', '设计吃水 T'), ('scantling_draft_m', '结构吃水 Ts'),
]
PURPOSES = {'cargo': '货舱', 'ballast_water': '压载水', 'fresh_water': '淡水',
            'diesel_oil': '柴油', 'service_liquid': '杂用液体',
            'fuel_oil': '燃油', 'lubricating_oil': '滑油', 'machinery': '机舱',
            'void': '空舱', 'unassigned': '未指定用途'}
CHAPTERS = {
    1: '母型船输入', 2: '主尺度确定与方案比较', 3: '三维船型与空间划分', 4: '邦戎曲线', 5: '静水力',
    6: '舱容、重心与自由液面', 7: '装载重量与重心', 8: '平衡浮态',
    9: '大倾角稳性', 10: '风压、进水角与稳性限值', 11: '静水纵强度',
    12: '许用货舱载荷', 13: '设计图纸', 14: '机桨匹配与续航', 15: 'EEDI 与建造成本',
}
GROUPS = [
    ('船型与基础性能', range(1, 7)),
    ('装载与安全性', range(7, 13)),
    ('图纸与技术经济性', (13, 14, 15)),
]


def relative_url(path, directory):
    return quote(os.path.relpath(path, directory).replace(os.sep, '/'))


def mesh_summary(study):
    if not study:
        return ''
    from fsgy_surf.reporting.html import table
    quality, point = study['quality'], study['hydro']
    x, y, z = quality['worst_center_m']
    body = '<h3>外板网格质量</h3>'+table([{
        '三角面数': quality['faces'], '最小角 / °': quality['min_angle_deg'],
        '最小角 5% 分位 / °': quality['p05_angle_deg'], '小于 10° 的面数': quality['below_10_deg'],
        '最大长短边比': quality['max_edge_ratio'], '长短边比 95% 分位': quality['p95_edge_ratio']}])
    body += (f'<p class="note">最小角所在面中心（X, Y, Z）为（{x:.3f}, {y:.3f}, {z:.3f}）m。'
             f'设计吃水 {point["draft_m"]:g} m 时，方形系数为 {point["CB"]:.5f}，'
             f'浮心距艉垂线 {point["LCB"]:.3f} m。</p>')
    if shape := study.get('shape'):
        body += table([{'变长方式': '9～13 站增减' if shape.get('preserve_ends') else '全长缩放',
                        '中段附加量 / m': shape['middle_delta_m'],
                        '前体向艏移站 / m': shape['fore_shift_m'],
                        '后体向艉移站 / m': shape['aft_shift_m']}])
        if shifts := shape.get('sac_shift_m'):
            body += table([{f'{station} 站附加移量 / m':value for station,value in zip((3,6,15,18),shifts)}])
    if sac := study.get('sac'):
        from fsgy_surf.reporting.html import chart
        body += '<h3>设计水线下横剖面面积曲线</h3>'
        body += chart('横剖面面积曲线 SAC', [('面积',[p['x_m'] for p in sac['points']],
                       [p['area_m2'] for p in sac['points']])], '距 AP / m', '面积 / m²')
        body += table([{'Cm':sac['cm'], 'Cp':sac['cp'], '网格型排水体积 / m³':point['VOLM'],
                        '邦戎积分 / m³':sac['volume_m3'], '体积偏差 / %':sac['volume_error_pct'],
                        '邦戎 LCB / m':sac['lcb_m'], 'LCB 偏差 / mm':sac['lcb_error_mm']}])
    if study.get('levels'):
        body += '<h3>平浮网格收敛对比</h3>'+table([{
            '网格': row['level'], '封闭面数': row['faces'], '排水量 / t': row['DISP'],
            '等效吃水差 / mm': row['equivalent_mm'], '湿表面积 / m²': row['WSA'],
            '水线面面积 / m²': row['WLA'], 'LCB / m': row['LCB'], 'VCB / m': row['VCB']}
            for row in study['levels']])
        body += '<p class="note">等效吃水差按各级排水量与细网格的差值及细网格每厘米吃水吨数折算。</p>'
        if 'gz15_m' in study['levels'][0]:
            body += '<h3>纵倾与横倾网格收敛对比</h3>'
            body += f'<p>纵倾取艏吃水减艉吃水 1 m。横倾取 15°，按设计网格排水量和纵向浮心固定重量与纵向重心，允许自由纵倾。假定 KG 为 {study["levels"][0]["kg_m"]:.3f} m，不计自由液面。偏差以细网格为基准。</p>'
            body += table([{'网格':v['level'], '纵倾排水量 / t':v['trim1_disp_t'],
                            '排水量差 / t':v['delta_trim1_disp_t'], '纵倾 LCB 差 / mm':1000*v['delta_trim1_lcb_m'],
                            '平浮 GM / m':v['gm_m'], 'GM 差 / mm':1000*v['delta_gm_m'],
                            'GZ / m':v['gz15_m'], 'GZ 差 / mm':1000*v['delta_gz15_m']} for v in study['levels']])
    return body


def model_section(url, geometry):
    groups = {}
    for space in geometry['compartments']:
        purpose = space['purpose']
        groups.setdefault(purpose, []).append(space['volume_m3'])
    rows = ''.join(
        f'<tr><td>{escape(PURPOSES.get(key, key))}</td><td>{len(volumes)}</td>'
        f'<td>{sum(volumes):,.2f}</td></tr>'
        for key, volumes in sorted(groups.items(), key=lambda item: -sum(item[1]))
    )
    return (
        '<div class="model-heading"><h3>船体与分舱模型</h3>'
        f'<a href="{escape(url)}" target="_blank" rel="noopener">独立查看 ↗</a></div>'
        f'<iframe class="model" src="{escape(url)}" title="三维船体与空间分舱" loading="lazy"></iframe>'
        + mesh_summary(geometry.get('mesh_study'))
        + '<h3>各用途空间容积</h3><div class="scroll"><table><thead><tr>'
        '<th>用途</th><th>区块数</th><th>几何容积 / m³</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>'
    )


def document(case_name, report_name, sections, dimensions, links=(), *, overview='', extra_style=''):
    title = f'{case_name} · {report_name}'
    navigation = []
    if overview:
        navigation.append('<div class="nav-group"><a href="#overview"><span>总</span>设计总览</a></div>')
    for label, stages in GROUPS:
        entries = ''.join(
            f'<li><a href="#stage-{stage:02d}"><span>{stage:02d}</span>{CHAPTERS[stage]}</a></li>'
            for stage in stages if stage in sections
        )
        if entries:
            navigation.append(f'<div class="nav-group"><p>{label}</p><ul>{entries}</ul></div>')
    sidebar = (
        '<aside class="chapters"><details class="chapter-menu" open><summary>章节导航</summary>'
        f'<nav aria-label="计算工序">{"".join(navigation)}</nav></details></aside>'
    ) if navigation else ''
    outline = (
        '<aside class="outline"><nav aria-labelledby="outline-label">'
        '<p id="outline-label">本页内容</p><ul id="chapter-outline"></ul></nav></aside>'
    ) if navigation else ''
    content = ''.join(
        f'<section id="stage-{stage:02d}" class="chapter">'
        f'<h2><span>{stage:02d}</span>{CHAPTERS[stage]}</h2>{body}</section>'
        for stage, body in sections.items()
    ) or '<p class="empty">本次运行仅生成报告。选择计算或出图任务后，报告将显示对应结果。</p>'
    sizes = ''.join(
        f'<div><dt>{label}</dt><dd>{dimensions[key]:g}<span>m</span></dd></div>'
        for key, label in DIMENSIONS if key in dimensions
    )
    summary = f'<dl class="particulars" aria-label="主尺度">{sizes}</dl>' if sizes else ''
    actions = ''.join(f'<a href="{escape(url)}">{escape(label)}</a>' for url, label in links)
    if actions:
        actions = f'<div class="report-actions">{actions}</div>'
    layout = 'page-shell' if navigation else 'page-shell report-only'
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)}</title><style>{STYLE}{extra_style}</style></head><body>'
        '<a class="skip-link" href="#content">跳转到正文</a>'
        '<header id="report-top" class="masthead"><div class="masthead-inner">'
        '<a class="brand" href="#content">Fsgy-surf</a>'
        f'<span class="report-type">{escape(report_name)}</span>'
        '<input type="search" id="jump" list="topics" aria-label="查找章节" placeholder="查找章节…" title="查找章节 (Ctrl + K)" autocomplete="off"><datalist id="topics"></datalist>'
        '<label class="theme-control">外观<select id="report-theme">'
        '<option value="auto">自动</option><option value="light">浅色</option>'
        '<option value="dark">深色</option></select></label></div></header>'
        f'<div class="{layout}">{sidebar}<main id="content" tabindex="-1">'
        f'<header class="report-intro"><p class="report-label">{escape(report_name)}</p><h1>{escape(case_name)}</h1>{summary}{actions}</header>'
        f'{overview}{content}</main>{outline}</div><script>{SCRIPT}</script></body></html>'
    )


STYLE = '''
:root {
  color-scheme: light dark;
  --paper: light-dark(#fff, #10202b);
  --panel: light-dark(#eff5f7, #192e3a);
  --ink: light-dark(#193448, #f1f1f3);
  --muted: light-dark(#486171, #b6bac5);
  --line: light-dark(#d5e2e7, #334854);
  --accent: light-dark(#006e76, #75dbe0);
  --accent-bg: light-dark(#dcf2f1, #183f46);
  --curve0: light-dark(#096da3, #71d3ff);
  --curve1: light-dark(#a74d13, #f5aa70);
  --curve2: light-dark(#6547a7, #cbb1ff);
  --curve3: light-dark(#a73063, #ff9cc4);
  --curve4: light-dark(#20704a, #8ee0ad);
  --bar: 4rem;
  --jump: 4.8rem;
  font: 16px/1.65 "Segoe UI", "Microsoft YaHei", system-ui, sans-serif;
  scroll-padding-top: var(--jump);
}
:root[data-theme="light"] { color-scheme: light; }
:root[data-theme="dark"] { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); }
a { color: var(--accent); text-underline-offset: .2em; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
main:focus { outline: none; }
.skip-link { position: fixed; z-index: 5; left: 1rem; top: 1rem; padding: .4rem .8rem; background: var(--paper); transform: translateY(-200%); }
.skip-link:focus { transform: none; }
.masthead { position: sticky; top: 0; z-index: 3; background:#10354b; border-bottom:2px solid #25959b; }
.masthead .brand { color:#fff; }
.masthead :is(h1,.theme-control,.report-type) { color:#d8e9ef; border-color:#547485; }
.masthead input,.masthead select { color:var(--ink); }
.masthead-inner { min-height: var(--bar); max-width: 110rem; margin: auto; display: flex; align-items: center; gap: 1rem; padding: .5rem 1.6rem; }
.brand { color: var(--accent); font-size: 1.15rem; font-weight: 700; text-decoration: none; white-space: nowrap; }
.report-type { border-left: 1px solid var(--line); padding-left: 1rem; color: var(--muted); font-size: .875rem; }
.theme-control { color: var(--muted); margin-left: auto; font-size: .875rem; white-space: nowrap; }
select { font: inherit; border: 1px solid var(--line); border-radius: .35rem; color: var(--ink); background: var(--paper); padding: .32rem .55rem; max-width: 100%; }
.theme-control select { margin-left: .45rem; }
.page-shell { display: grid; grid-template-columns: 15rem minmax(0, 1fr) 13rem; max-width: 110rem; min-height: calc(100vh - var(--bar)); margin: auto; align-items: start; }
.chapters, .outline { position: sticky; top: calc(var(--bar) + 1px); max-height: calc(100vh - var(--bar) - 1px); overflow: auto; }
.chapters { min-height: calc(100vh - var(--bar) - 1px); padding: 1.9rem 1rem; background: var(--paper); border-right: 1px solid var(--line); }
.chapter-menu > summary { display: none; }
.nav-group + .nav-group { margin-top: 1.1rem; }
.nav-group > p, .outline nav > p { margin: 0 0 .55rem; padding-inline: .55rem; font-size: .81rem; color: var(--muted); font-weight: 650; }
.chapters ul, .outline ul, .file-links, .legend { list-style: none; padding: 0; margin: 0; }
.chapters a, .outline a { display: block; padding: .44rem .35rem; color: var(--ink); border-radius: .3rem; text-decoration: none; font-size: .875rem; line-height: 1.45; }
.chapters a { display: grid; grid-template-columns: 1.35rem 1fr; gap: .45rem; }
.chapters a span, .chapter h2 span { font-variant-numeric: tabular-nums; color: var(--muted); }
.chapters a:hover, .outline a:hover { background: var(--panel); text-decoration: underline; }
.chapters a[aria-current], .outline a[aria-current] { background: var(--accent-bg); color: var(--accent); font-weight: 650; }
.chapters a[aria-current] span { color: inherit; }
.outline { padding: 2.1rem .85rem 1rem 0; }
.outline nav { padding-left: .75rem; border-left: 1px solid var(--line); }
.outline .topic a { padding-left: 1.05rem; font-size: .81rem; }
main { width: 100%; min-width: 0; max-width: 76rem; margin: 0 auto; padding: 2rem clamp(1.3rem, 2.25vw, 2.6rem) 4rem; }
.report-only { display: block; }
.report-intro { padding-bottom: 1.35rem; border-bottom: 1px solid var(--line); }
h1, h2, h3 { line-height: 1.35; }
h1 { font-size: clamp(1.65rem, 3vw, 2.3rem); letter-spacing: -.035em; margin: 0; overflow-wrap: anywhere; }
h2 { font-size: 1.36rem; margin: 0 0 1.1rem; }
h3 { font-size: 1.12rem; margin: 1.55rem 0 .65rem; }
p { margin: .8rem 0; }
.particulars { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 1.4rem 0 0; border-block: 1px solid var(--line); background: var(--panel); }
.particulars div { padding: .65rem .9rem; border-bottom: 1px solid var(--line); }
.particulars div:nth-last-child(-n+3) { border-bottom: 0; }
.particulars dt { color: var(--muted); font-size: .82rem; }
.particulars dd { margin: 0; font-size: 1.25rem; font-weight: 650; font-variant-numeric: tabular-nums; }
.particulars dd span { padding-left: .35em; color: var(--muted); font-weight: 400; font-size: .82rem; }
.report-actions, .file-links { display: flex; flex-wrap: wrap; gap: .5rem .75rem; }
.report-actions { margin-top: 1.2rem; }
.report-actions a { display: inline-block; border: 1px solid var(--line); border-radius: .35rem; padding: .42rem .85rem; font-weight: 600; text-decoration: none; }
.report-actions a:first-child, .report-actions a:hover { background: var(--accent-bg); border-color: transparent; }
.chapter { padding: 1.8rem 0; border-bottom: 1px solid var(--line); }
.chapter h2 span { margin-right: .65rem; font-size: .83rem; vertical-align: .15rem; }
.note { color: var(--muted); font-size: .9rem; padding-left: .8rem; border-left: 2px solid var(--line); }
.scroll { isolation:isolate; overflow: auto; margin: .75rem 0 1.1rem; border-block: 1px solid var(--line); }
table { width: 100%; border-collapse: collapse; font-size: .85rem; font-variant-numeric: tabular-nums; }
th, td { padding:.62rem .7rem; border-bottom:1px solid var(--line); text-align:right; min-width:6rem; max-width:24rem; overflow-wrap:anywhere; }
th { position:sticky; top:0; z-index:1; }
td:first-child, th:first-child { text-align:left; background:var(--panel); position:sticky; left:0; }
th:first-child { z-index:2; }
.scroll { max-height: min(34rem,70vh); }
.screening .scroll { margin-bottom:.5rem; }
@media screen {
  .screening th, .screening td { min-width:auto; max-width:none; white-space:nowrap; padding:.55rem .65rem; }
}
.screen-reasons { border-bottom:1px solid var(--line); font-size:.9rem; text-align:left; }
.screen-reasons summary { padding:.55rem .8rem; color:var(--accent); cursor:pointer; font-weight:600; }
.screen-reasons summary:hover, .screen-reasons[open] summary { background:var(--panel); }
.screen-reasons ol { margin:.35rem 0 .65rem; padding-inline:3.2rem .75rem; font-variant-numeric:tabular-nums; }
.screen-reasons li { padding:.35rem .3rem; line-height:1.65; break-inside:avoid; }
.screen-reasons li + li { border-top:1px dashed var(--line); }
.screen-reasons li::marker { color:var(--muted); }
.chapter p { max-width:52em; }
.chapter, .report-intro, .file-links li, .report-actions a { overflow-wrap:anywhere; min-width:0; }
.formula { display:block; max-width:100%; margin:.8rem 0; padding:.7rem 1rem; overflow-x:auto; white-space:nowrap;
  font:1.05rem/1.9 "Cambria Math","Times New Roman","Microsoft YaHei",serif; color:var(--ink);
  background:var(--panel); border-left:3px solid var(--accent); font-variant-numeric:tabular-nums; }
.formula sub,.formula sup { font-size:.74em; line-height:0; }
.drawing { width:100%; display:block; background:#111d2b; border-radius:.35rem; }
#stage-13 section:has(.drawing) { margin-top:1.6rem; border-top:1px solid var(--line); }
#stage-13 section:has(.drawing) h3 { display:inline-block; margin:1rem 1rem .75rem 0; }
#stage-13 section:has(.drawing) p { display:inline-flex; align-items:center; gap:.6rem; font-size:.875rem; }
#stage-13 section:has(.drawing) a { color:var(--accent); font-weight:600; }
.report-label { font-weight:600; font-size:.9rem; color:var(--accent); margin:0 0 .4rem; }
#jump { font:inherit; font-size:.9rem; background:var(--paper); color:var(--ink); border:1px solid var(--line);
  border-radius:.45rem; min-width:0; width:min(25vw,23rem); padding:.52rem .8rem; margin-inline:auto; }
@media(min-width:84rem) { .particulars { grid-template-columns:repeat(6,minmax(0,1fr)); } .particulars div { border:0; padding:.65rem; } }
th { background: var(--panel); }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover { background: var(--panel); }
.model-heading { display:flex; align-items:baseline; justify-content:space-between; gap:.5rem; }
.model-heading a { font-size:.86rem; white-space:nowrap; }
.model { display:block; width:100%; height:clamp(31rem,65vh,44rem); border:1px solid var(--line); border-radius:.45rem; background:var(--paper); }
.chapter h2 span { color:var(--accent); border-bottom:2px solid; font-size:1rem; }
.chapters a[aria-current] { box-shadow:inset 3px 0 var(--accent); }
.particulars { border-top:2px solid var(--accent); }
.particulars dd { color:var(--accent); }
tbody tr:nth-child(even):not(:hover) { background:color-mix(in srgb,var(--panel) 48%,transparent); }
tbody tr:hover td { background:var(--accent-bg); }
@media(max-width:48rem) { .model { height:36rem; } }
.selector { display: flex; flex-wrap: wrap; gap: .45rem .8rem; align-items: center; margin: 1.15rem 0; color: var(--muted); }
.source-files { margin-top: 1rem; padding-top: .6rem; border-top: 1px solid var(--line); }
.source-files > summary, .chapter-menu > summary { cursor: pointer; }
.file-links { font-size: .85rem; margin-top: .55rem; }
.file-links a { overflow-wrap: anywhere; }
.plots { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; margin-block: .65rem 1rem; }
.plot { min-width: 0; margin: .9rem 0 1.2rem; padding: .65rem .8rem .35rem; border: 1px solid var(--line); border-radius: .35rem; }
.plots .plot { margin: 0; }
.plot figcaption { font-weight: 650; font-size: .92rem; }
.plot svg { display: block; width: 100%; }
.plot text { font: 16px "Segoe UI", "Microsoft YaHei", system-ui, sans-serif; fill: var(--muted); font-variant-numeric: tabular-nums; }
.plot-grid { fill: none; stroke: var(--line); }
.plot-axes { fill: none; stroke: var(--muted); }
.curve-0 { color: var(--curve0); } .curve-1 { color: var(--curve1); }
.curve-2 { color: var(--curve2); } .curve-3 { color: var(--curve3); } .curve-4 { color: var(--curve4); }
.legend { display: flex; flex-wrap: wrap; gap: .35rem .85rem; margin-top: .4rem; font-size: .78rem; }
.legend li::before { content: ""; display: inline-block; width: .85rem; margin-right: .3rem; border-top: 2px solid currentColor; vertical-align: .24em; }
[hidden] { display: none !important; }
@media (max-width: 73rem) {
  .page-shell { grid-template-columns: 13rem minmax(0, 1fr); }
  .outline { display: none; }
}
@media (max-width: 48rem) {
  :root { --bar: 3.25rem; --jump: 6.8rem; }
  .masthead-inner { padding-inline: .9rem; gap: .65rem; }
  .brand { font-size: 1rem; }
  .report-type { display:none; }
  #jump { flex:1; margin:0; padding-inline:.5rem; }
  .report-actions { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); }
  .report-actions a { text-align:center; font-size:.82rem; padding:.45rem; }
  .particulars { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .particulars div:nth-last-child(3) { border-bottom:1px solid var(--line); }
  .chapter-menu { background:var(--paper); }
  .theme-control { font-size:0; }
  .theme-control select { font-size:.8rem; margin-left:.25rem; }
  .page-shell { display: block; }
  .chapters { z-index: 2; min-height: 0; max-height: min(65vh, 29rem); border-right: 0; border-bottom: 1px solid var(--line); padding: 0 .9rem; }
  .chapter-menu > summary { display: list-item; padding: .55rem 0; font-size: .9rem; font-weight: 650; }
  .chapter-menu nav { padding: .3rem 0 1rem; }
  main { padding: 1.55rem .9rem 2.5rem; }
  h2 { font-size: 1.32rem; }
  .particulars div { padding: .55rem .65rem; }
  .particulars dt { font-size: .72rem; }
  .particulars dd { font-size: 1.08rem; }
  .plots { grid-template-columns: 1fr; }
  .plot text { font-size: 16px; }
}
@media print {
  :root { color-scheme: light !important; }
  .masthead, .chapters, .outline, .report-actions, .model-heading, .model, .selector, .source-files { display: none; }
  .page-shell { display: block; }
  main { padding: 0; max-width: none; }
  .report-intro, .chapter { border: 0; }
  .chapter { padding: 1rem 0; }
  .plot { break-inside: avoid; }
  .scroll { overflow: visible; }
  @page { size:A4 landscape; margin:13mm; }
  .scroll { max-height:none; }
  table { table-layout:fixed; font-size:8pt; }
  th,td,th:first-child,td:first-child { position:static; min-width:0; padding:.22rem; }
  .formula { white-space:normal; overflow:visible; break-inside:avoid; }
  tr,.drawing { break-inside:avoid; }
  h2,h3,summary { break-after:avoid; }
  .particulars { grid-template-columns:repeat(6,1fr); }
}
'''


SCRIPT = '''
// 打印时显示各方案明细，返回页面后恢复原来的折叠状态。
let printDetails = [];
window.addEventListener("beforeprint", () => {
  printDetails = [...document.querySelectorAll(".screen-reasons:not([open]), details.analysis:not([open]):has(.screening)")];
  printDetails.forEach(item => item.open = true);
});
window.addEventListener("afterprint", () => printDetails.forEach(item => item.open = false));
const theme = document.getElementById("report-theme");
const theme_key = "fsgy_surf_report_theme";
try { theme.value = localStorage.getItem(theme_key) || "auto"; } catch {}
// 离线打开时，各 HTML 文件的本地存储可能相互独立。
const linkedTheme = new URLSearchParams(location.search).get("theme");
if (["auto", "light", "dark"].includes(linkedTheme)) theme.value = linkedTheme;
if (!theme.value) theme.value = "auto";
const reportLinks = [...document.querySelectorAll('main a[href$=".html"]')];
const model = document.querySelector("iframe.model");
function syncModelTheme() {
  model.contentWindow.postMessage({reportTheme: theme.value}, "*");
}
model?.addEventListener("load", syncModelTheme);
function apply_theme() {
  document.documentElement.dataset.theme = theme.value;
  if (model) syncModelTheme();
  for (const link of reportLinks) {
    const url = new URL(link.href);
    url.searchParams.set("theme", theme.value);
    link.href = url.href;
  }
}
apply_theme();
theme.addEventListener("change", () => {
  apply_theme();
  try { localStorage.setItem(theme_key, theme.value); } catch {}
});

document.querySelectorAll("[data-switch]").forEach(select => {
  const group = select.dataset.switch;
  const panels = document.querySelectorAll(`[data-panel^="${group}-"]`);
  select.addEventListener("change", () => {
    for (const panel of panels) panel.hidden = panel.dataset.panel !== group + "-" + select.value;
  });
});

const menu = document.querySelector(".chapter-menu");
if (menu) {
  const narrow = matchMedia("(max-width: 48rem)");
  const sync_menu = () => { menu.open = !narrow.matches; };
  sync_menu();
  narrow.addEventListener("change", sync_menu);
  const links = [...menu.querySelectorAll("a")];
  const chapters = links.map(link => document.getElementById(link.hash.slice(1)));
  const outline = document.getElementById("chapter-outline");
  const topics = chapters.map(chapter => {
    const heading = chapter.querySelector("h2");
    const headings = [...chapter.querySelectorAll("h3")].filter(topic => !topic.closest("details"));
    return [[heading, chapter.id, heading.lastChild.textContent], ...headings.map((topic, i) => {
      topic.id = chapter.id + "-topic-" + (i + 1);
      return [topic, topic.id, topic.textContent];
    })];
  });
  const jump = document.getElementById("jump");
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      jump.focus();
      jump.select();
    }
  });
  const targets = new Map();
  for (const [i, entries] of topics.entries()) {
    for (const [heading, id, label] of entries) {
      const key = links[i].textContent + (id === chapters[i].id ? "" : " · " + label);
      const unique = targets.has(key) ? key + " · " + (targets.size + 1) : key;
      targets.set(unique, id);
      document.getElementById("topics").append(new Option(unique, unique));
    }
  }
  function goToTopic() {
    const match = targets.has(jump.value) ? jump.value :
      [...targets.keys()].find(key => key.toLowerCase().includes(jump.value.trim().toLowerCase()));
    if (!jump.value.trim() || !match) return;
    location.hash = targets.get(match);
    jump.value = "";
    jump.blur();
    if (narrow.matches) menu.open = false;
  }
  jump.addEventListener("input", () => { if (targets.has(jump.value)) goToTopic(); });
  jump.addEventListener("keydown", e => { if (e.key === "Enter") goToTopic(); });
  let active_chapter = -1;
  let pending = false;

  function update_navigation() {
    pending = false;
    const offset = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop);
    let index = 0;
    for (let i = 1; i < chapters.length; i++) {
      if (chapters[i].getBoundingClientRect().top > offset + 4) break;
      index = i;
    }
    if (index !== active_chapter) {
      if (active_chapter >= 0) links[active_chapter].removeAttribute("aria-current");
      active_chapter = index;
      links[index].setAttribute("aria-current", "location");
      if (!narrow.matches) {
        const pane = menu.parentElement;
        const y = links[index].getBoundingClientRect().top - pane.getBoundingClientRect().top;
        if (y < 0 || y + 40 > pane.clientHeight) pane.scrollTop += y - pane.clientHeight / 2;
      }
      const entries = topics[index].map(([, id, label], i) => {
        const item = document.createElement("li");
        const link = document.createElement("a");
        if (i) item.className = "topic";
        link.href = "#" + id;
        link.textContent = label;
        item.append(link);
        return item;
      });
      outline.replaceChildren(...entries);
    }
    let selected = 0;
    for (let i = 1; i < topics[index].length; i++) {
      if (topics[index][i][0].getBoundingClientRect().top > offset + 4) break;
      selected = i;
    }
    [...outline.querySelectorAll("a")].forEach((link, i) => {
      if (i === selected) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }

  function queue_update() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(update_navigation);
  }
  for (const link of links) {
    link.addEventListener("click", () => {
      if (narrow.matches) menu.open = false;
      queue_update();
    });
  }
  addEventListener("scroll", queue_update, { passive: true });
  addEventListener("resize", queue_update);
  addEventListener("load", queue_update);
  update_navigation();
}
'''
