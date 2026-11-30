"""12: Assemble the selected calculations into an offline results report."""
import html
from pathlib import Path
from fsgy_surf.io.files import save_json, write_csv
from fsgy_surf.reporting.html import table, chart
from report_layout import DIMENSIONS, document, relative_url


def run(ctx):
    out = ctx.output(12)
    sections, inventory, actions = {}, [], []
    viewer = ctx.output(2)/'ship.html' if 2 in ctx.data else None
    if viewer and viewer.is_file():
        actions.append((relative_url(viewer, out), '打开三维模型'))
    for stage, data in sorted(ctx.data.items()):
        if stage == 13:
            index = Path(data['index_file'])
            files = [(index, '打开设计图纸索引')] if index.is_file() else []
            if files:
                actions.append((relative_url(index, out), '查看设计图纸'))
        else:
            files = [(path, path.name) for path in sorted(ctx.output(stage).iterdir())
                     if path.suffix in ('.csv', '.json', '.html', '.obj', '.stl', '.vtk', '.dxf')]
        links = []
        for path, label in files:
            relative = relative_url(path, out)
            links.append(f'<li><a href="{relative}">{html.escape(label)}</a></li>')
        inventory.append(dict(stage=stage, result_files=len(links)))
        body = ''
        if stage == 1:
            body += table([{'参数': label, '母型 / m': data['dimensions'].get(key)}
                           for key, label in DIMENSIONS])
        elif stage == 2:
            body += table([data['dimensions']])
            body += table([dict(structure_mass_t=data['structure_mass_t'], structure_center_m=data['structure_center_m'])])
            body += f'<p class="note">{html.escape(data["model_scope"])}</p>'
            if viewer and viewer.is_file():
                body += (f'<iframe class="model" src="{relative_url(viewer, out)}" '
                         'title="三维船体与空间分舱" loading="lazy"></iframe>')
        elif stage == 3:
            arrays = ctx.arrays(data['arrays_file'])
            body += chart('邦戎曲线', [(f'X={x:.3f} m', arrays['draft_m'], areas)
                for x, areas in zip(arrays['x_m'][::max(1, len(arrays['x_m'])//5)],
                                    arrays['area_m2'][::max(1, len(arrays['x_m'])//5)])], '吃水 / m', '面积 / m²')
        elif stage == 4:
            body += '<h3>设计吃水 T</h3>'+table([data['design_point']])
            if scantling_point := data.get('scantling_point'):
                body += '<h3>结构吃水 Ts</h3>'+table([scantling_point])
            if particulars := data.get('principal_particulars', {}).get('rows'):
                body += '<h3>设计输入与复算</h3>'+table(particulars)
            arrays = ctx.arrays(data['arrays_file'])
            body += '<h3>各吃水曲线</h3><div class="plots">'
            for field, label, unit in [('VOLM', '型排水体积', 'm³'),
                                       ('KMT', '横稳心高度 KMT', 'm'), ('LCB', '纵向浮心 LCB', 'm')]:
                body += chart(label, [(f'纵倾 {trim:g} m', arrays['draft_m'], values)
                    for trim, values in zip(arrays['trim_m'], arrays[field])], '吃水 / m', unit)
            body += '</div>'
        elif stage == 5:
            body += table(data['compartments'])
        elif stage == 6:
            body += table([dict(case_id=c['case_id'], **c['calculated']['total']) for c in data['cases']])
        elif stage == 7:
            body += table([dict(case_id=c['case_id'], **{k: c['calculated'][k] for k in
                ['T_m', 'TA_m', 'TF_m', 'trim_m', 'heel_deg', 'GM_m']}) for c in data['cases']])
        elif stage == 8:
            for case in data['cases']:
                body += chart(case['curve_id']+' · GZ', [('GZ', [p['angle_deg'] for p in case['points']],
                    [p['GZ_m'] for p in case['points']])], '横倾 / °', 'GZ / m')
                body += table([case['summary']])
        elif stage == 9:
            body += table(data['cases'])
        elif stage == 10:
            for case in data['cases']:
                body += table([dict(case_id=case['case_id'], **case['extrema'])])
                for field, label, unit in [('SF_t', '剪力', 't'), ('BM_tm', '弯矩', 't·m')]:
                    body += chart(case['case_id']+' · '+label,
                        [(field, case['curve']['x_m'], case['curve'][field])], 'X / m', unit)
        elif stage == 11:
            body += table(data['results'])
        if links:
            opened = ' open' if not body else ''
            body += (f'<details class="source-files"{opened}><summary>结果文件（{len(links)}）</summary>'
                     f'<ul class="file-links">{"".join(links)}</ul></details>')
        sections[stage] = body
    name = ctx.config.get('name', ctx.case_dir.name)
    dimensions = ctx.data.get(2, ctx.data.get(1, {})).get('dimensions', {})
    path = out/'report.html'
    path.write_text(document(name, '综合计算报告', sections, dimensions, actions), encoding='utf-8')
    save_json(out/'results.json', {str(stage): data for stage, data in ctx.data.items() if stage != 1})
    write_csv(out/'stages.csv', inventory)
    return dict(report_file=str(path), result_file=str(out/'results.json'), stages=list(ctx.data))
