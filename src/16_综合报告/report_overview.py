"""综合报告的设计结论和计算明细。"""
from collections import Counter
from html import escape

from fsgy_surf.reporting.html import table
from report_layout import relative_url


def overview(data, review=''):
    lines = []

    def item(stage, title, text):
        lines.append(f'<a class="finding" href="#stage-{stage:02d}">'
                     f'<strong>{title}</strong><span>{escape(text)}</span><b>{stage:02d} →</b></a>')

    if design := data.get(2):
        from principal_design import MODES, scheme_name
        chosen = design.get('chosen')
        if chosen:
            code = chosen['code']
            text = f"{MODES[design['mode']]}采用 {code} 案（{scheme_name(code)}）"
            recommended = next((r for r in design['rows'] if r['code']==design.get('recommended')), None)
            if recommended and code != recommended['code']:
                text += f"，自动推荐 {recommended['code']} 案"
                if chosen['dimensions'] == recommended['dimensions']:
                    text += '，两案主尺度一致'
            item(2, '主尺度方案', text)
        else:
            item(2, '主尺度方案', '未选定，请检查约束和方案初筛结果')
    balance = data.get(5, {}).get('principal_particulars', {}).get('deadweight_balance')
    if balance:
        text = f"目标载重量 {balance['target_deadweight_t']:,.0f} t"
        if balance['draft_m'] is not None:
            text += f"，平浮吃水 {balance['draft_m']:.4f} m，空船重量 {balance['lightweight_t']:,.2f} t"
        else:
            text += f"，未达到目标，上限吃水可载 {balance['upper_deadweight_t']:,.2f} t"
        item(5, '载重平衡', text)
    loads = [r for r in data.get(8, {}).get('loading_summary', []) if r.get('scantling_draft_margin_m') is not None]
    if loads:
        limiting = min(loads, key=lambda r:r['scantling_draft_margin_m'])
        margin = limiting['scantling_draft_margin_m']
        item(8, '装载吃水', f"{len(loads)} 个工况中，{limiting.get('description') or limiting['case_id']}的结构吃水余量最小，为 {margin*1000:.1f} mm")
    if cases := data.get(10, {}).get('summary'):
        for key, label in [('basic_status','基本稳性'), ('course_weather_status','课程风浪')]:
            counts = Counter(c.get(key,c['weather_status']) for c in cases)
            words = {'pass':'满足', 'fail':'不满足', 'pending':'判定依据不完整'}
            text = '，'.join(f"{n} 个工况{words.get(k,'未判定')}" for k,n in counts.items())
            item(10, label, text)
        if 'weather_calculated' in cases[0]:
            bounds = [r['wind'] for r in data[10]['cases'] if r['wind']]
            if bounds and all(w['interval_min_ratio'] is not None for w in bounds):
                item(10,'连续横摇校核',f"0°～35° 内最小面积比 {min(w['interval_min_ratio'] for w in bounds):.4f}，"
                     f"最小临界角余量 {min(w['interval_margin_deg'] for w in bounds):.2f}°")
    if rows := data.get(12, {}).get('results'):
        n = sum(r['status']=='范围内' for r in rows)
        item(12, '货舱载荷', f"{n} / {len(rows)} 项在输入的许用范围内")
    if power := data.get(14):
        engine = power.get('selected_engine')
        text = (f"{engine['model']}，SMCR {engine['smcr_kW']:,.0f} kW，设计吃水下 CSR 航速 "
                f"{power['design_csr']['speed_kn']:.2f} kn") if engine else '未选出适配机桨'
        item(14, '推进性能', text)
    if assessment := data.get(15):
        item(15, '建造概算', f"{assessment['cost']['total_CNY']/10000:,.2f} 万元")
    if not lines:
        return ''
    return ('<section id="overview" class="chapter"><h2>设计总览</h2>'
            '<div class="findings">'+''.join(lines)+'</div>'+review+'</section>')


def details(title, body):
    return f'<details class="analysis"><summary>{escape(title)}</summary>{body}</details>'


def measurements(rows, columns):
    return table([{title:r.get(key) for key,title in columns} for r in rows])


def drawing_links(data, out):
    links = []
    for drawing in data.get('files', []):
        title = escape(drawing['title'])
        targets = ' · '.join(f'<a href="{relative_url(drawing[k],out)}">{label}</a>'
                             for k,label in [('svg','预览'),('dxf','下载 DXF')] if drawing.get(k))
        links.append(f'<li><strong>{title}</strong>　{targets}</li>')
    return '<ul class="plans">'+''.join(links)+'</ul>' if links else ''


STYLE = """
.finding { display:grid; grid-template-columns:7rem minmax(0,1fr) auto; align-items:baseline; gap:.65rem;
  padding:.6rem .8rem; color:var(--ink); text-decoration:none; font-size:.93rem;
  border-bottom:1px solid var(--line); font-variant-numeric:tabular-nums; }
.finding b { color:var(--accent); font-size:.8rem; }
.finding:hover { background:var(--accent-bg); }
.findings { border-top:2px solid var(--accent); }
.analysis { border-block-start:1px solid var(--line); padding:.6rem 0; }
.analysis summary { font-weight:600; cursor:pointer; color:var(--accent); }
.plans { list-style:none; padding:0; display:grid; gap:.8rem; grid-template-columns:repeat(auto-fit,minmax(min(16rem,100%),1fr)); }
@media(max-width:48rem) {
  .finding { grid-template-columns:minmax(0,1fr) auto; gap:.2rem; }
  .finding span { grid-row:2; grid-column:1/-1; }
}
@media print {
  #overview { break-after:page; }
  .finding { break-inside:avoid; }
  .finding b,.analysis:not([open]) { display:none; }
}
"""
