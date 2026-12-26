"""16: Assemble the selected calculations into an offline results report."""
import html
from pathlib import Path
from fsgy_surf.io.files import save_json, write_csv
from fsgy_surf.reporting.html import table, chart, deadweight_balance_note
from report_layout import DIMENSIONS, model_section, document, relative_url
from report_overview import overview, details, measurements, drawing_links, STYLE
from intact_report import summary_table, weather_summary, SIDE
from technical_specification import technical_sections
from course_review import course_review


def run(ctx):
    out = ctx.output(16)
    sections, inventory, actions = {}, [], []
    if ctx.config.get('operations', {}).get('enabled'):
        actions.append(('../17_营运优化/index.html', '自动配载与营运优化'))
    freeboard = {}
    name = ctx.config.get('name', ctx.case_dir.name)
    dimensions = ctx.data.get(3, ctx.data.get(1, {})).get('dimensions', {})
    if 3 not in ctx.data and (chosen := ctx.data.get(2, {}).get('chosen')):
        dimensions = chosen['dimensions']
    names = {c['case_id']:c.get('description') or c['case_id'] for c in ctx.data.get(7,{}).get('cases',[])}
    spaces = {r['id']:r['name'] for r in ctx.data.get(3,{}).get('compartments',[])}
    notes = technical_sections(ctx)
    if notes:
        spec_file = out/'technical_specification.html'
        spec_file.write_text(document(name, '技术规格书（课程设计）', notes, dimensions), encoding='utf-8')
        actions.append((spec_file.name, '技术规格书'))
    viewer = ctx.output(3)/'ship.html' if 3 in ctx.data else None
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
            from principal_design import screening_table, summary
            if data['rows']:
                rows = [{'方案':r['code'], '垂线间长 / m':r['dimensions'].get('lbp_m'),
                         '型宽 / m':r['dimensions'].get('beam_m'), '空船 / t':r.get('lightweight_t'),
                         '夏季吃水 / m':r.get('summer_draft_m'), '概算 / 万元':r.get('cost_10k')}
                        for r in data['rows']]
                body += screening_table(rows, data['rows'])
            body += details('计算依据、完整比选与迭代过程', summary(data))
            actions.append((relative_url(ctx.output(2)/'principal_design.html',out), '主尺度方案比较'))
        elif stage == 3:
            x,y,z = data['structure_center_m']
            body += table([{'模型结构重量 / t':data['structure_mass_t'], '纵向重心 / m':x,
                            '横向重心 / m':y, '垂向重心 / m':z}])
            body += f'<p class="note">主船体采用虚拟甲板封闭，模型划分为 {len(spaces)} 个空间。结构重量仅计船壳与主要隔板。</p>' 
            if viewer and viewer.is_file():
                body += model_section(relative_url(viewer, out), data)
        elif stage == 4:
            arrays = ctx.arrays(data['arrays_file'])
            body += chart('邦戎曲线', [(f'纵坐标 {x:.3f} m', arrays['draft_m'], areas)
                for x, areas in zip(arrays['x_m'][::max(1, len(arrays['x_m'])//5)],
                                    arrays['area_m2'][::max(1, len(arrays['x_m'])//5)])], '吃水 / m', '面积 / m²')
        elif stage == 5:
            points = [dict(condition=label, **data[key]) for key,label in
                      [('design_point','设计吃水'),('scantling_point','结构吃水')] if data.get(key)]
            body += '<h3>静水力对比</h3>'+measurements(points, [
                ('condition','状态'),('draft_m','吃水 / m'),('DISP','排水量 / t'),('CB','方形系数'),
                ('LCB','纵向浮心 / m'),('VCB','垂向浮心 / m'),('KMT','横稳心高度 / m')])
            particulars = data.get('principal_particulars', {})
            if particulars.get('rows'):
                body += '<h3>设计输入与复算</h3>'+deadweight_balance_note(particulars)
                body += measurements(particulars['rows'], [('label','参数'),('unit','单位'),
                    ('input_value','设计输入'),('calculated_value','复算值'),('adopted_value','采用值'),('difference','差值')])
            if settings := ctx.config.get('hydrostatics', {}).get('freeboard'):
                from freeboard import freeboard_report
                body += freeboard_report(ctx, settings, out, freeboard)
            arrays = ctx.arrays(data['arrays_file'])
            body += '<h3>各吃水曲线</h3><div class="plots">'
            for field, label, unit in [('VOLM', '型排水体积', 'm³'),
                                       ('KMT', '横稳心高度 KMT', 'm'), ('LCB', '纵向浮心 LCB', 'm')]:
                body += chart(label, [(f'纵倾 {trim:g} m', arrays['draft_m'], values)
                    for trim, values in zip(arrays['trim_m'], arrays[field])], '吃水 / m', unit)
            body += '</div>'
        elif stage == 6:
            body += measurements(data['compartments'], [('name','舱室'),('id','编号'),
                    ('volume_m3','几何容积 / m³'),('net_volume_m3','净容积 / m³'),
                    ('CGX_m','纵向重心 / m'),('CGY_m','横向重心 / m'),('CGZ_m','垂向重心 / m'),
                    ('maximum_free_surface_IT_m4','最大自由液面惯性矩 / m⁴')])
        elif stage == 7:
            mapping = [{'工况编号':key,'中文名称':value} for key,value in names.items()]
            write_csv(out/'工况编号对照.csv',mapping)
            body += details('数据文件中的工况编号和舷侧', table(mapping)+
                            '<p>PS 或 port 表示左舷，SB 或 starboard 表示右舷。工况曲线编号由工况编号和舷侧组成。</p>'
                            '<p><a href="工况编号对照.csv">下载工况编号对照表</a></p>')
            body += measurements([dict(case_id=names[c['case_id']], **c['calculated']['total']) for c in data['cases']],
                [('case_id','工况'),('mass_t','总重量 / t'),('LCG_m','纵向重心 / m'),('TCG_m','横向重心 / m'),
                 ('KG_m','垂向重心 / m'),('FSM_tm','自由液面力矩 / t·m')])
            if groups := data.get('lightship_groups'):
                labels = {'steel':'钢料', 'machinery':'机电', 'outfit':'舾装'}
                body += '<h3>空船分组重量与重心</h3>'+table([{'工况':names[v['case_id']],
                         '分组':labels.get(v['group'],v['group']), '质量 / t':v['mass_t'],
                         'LCG / m':v['LCG_m'], 'TCG / m':v['TCG_m'], 'KG / m':v['KG_m'],
                         '纵向力矩 / t·m':v['longitudinal_moment_tm'], '垂向力矩 / t·m':v['vertical_moment_tm']}
                        for v in groups])
        elif stage == 8:
            if data.get('loading_summary'):
                body += table([{'工况': row.get('description') or row['case_id'], '载荷 / t': row['deadweight_t'],
                               '货物 / t': row['cargo_t'], '艏吃水 / m': row['forward_draft_m'],
                               '艉吃水 / m': row['aft_draft_m'], '纵倾 / m': row['trim_m'],
                               'GM / m': row['GM_m'], '结构吃水余量 / m': row['scantling_draft_margin_m'],
                               '桨尖浸深 / m': row['propeller_tip_immersion_m']}
                               for row in data['loading_summary']])
            else:
                body += table([dict(case_id=names[c['case_id']], **{k: c['calculated'][k] for k in
                    ['T_m', 'TA_m', 'TF_m', 'trim_m', 'heel_deg', 'GM_m']}) for c in data['cases']])
        elif stage == 9:
            body += measurements([dict(curve=names[c['case_id']]+' · '+SIDE[c['side']], **c['summary']) for c in data['cases']],
                [('curve','工况与舷侧'),('GZmax_m','最大 GZ / m'),('GZmax_angle_deg','对应角 / °'),
                 ('AVS_sealed_hull_deg','封闭船体稳性消失角 / °'),('area_0_30_mrad','0～30° 面积 / m·rad'),
                 ('area_0_40_mrad','0～40° 面积 / m·rad')])
            for case in data['cases']:
                label = names[case['case_id']]+' · '+SIDE[case['side']]
                plot = chart(label+' · 复原力臂 GZ', [('GZ', [p['angle_deg'] for p in case['points']],
                    [p['GZ_m'] for p in case['points']])], '横倾 / °', 'GZ / m')
                body += details(label+' 复原力臂曲线',plot)
        elif stage == 10:
            report = Path(data['report_file'])
            body += f'<p><a href="{relative_url(report, out)}">查看完整稳性计算</a></p>'
            body += summary_table(data['summary'])
            body += weather_summary(data)
            if any(r['wind'] for r in data['cases']):
                url = relative_url(report.parent/'风浪衡准逐舷校核.csv',out)
                body += f'<p><a href="{url}">下载逐舷横摇角、面积与判定明细</a></p>'
        elif stage == 11:
            body += measurements([dict(case_id=names[c['case_id']], **c['extrema']) for c in data['cases']],
                [('case_id','工况'),('SF_max_t','最大剪力 / t'),('SF_min_t','最小剪力 / t'),
                 ('BM_hogging_max_tm','中拱弯矩 / t·m'),('BM_sagging_min_tm','中垂弯矩 / t·m')])
            for case in data['cases']:
                plots = ''
                for field, label, unit in [('SF_t', '剪力', 't'), ('BM_tm', '弯矩', 't·m')]:
                    plots += chart(names[case['case_id']]+' · '+label,
                        [(label, case['curve']['x_m'], case['curve'][field])], 'X / m', unit)
                body += details(names[case['case_id']]+' 剪力与弯矩曲线',plots)
        elif stage == 12:
            body += '<p>'+html.escape(data.get('basis', ''))+'</p>'
            payloads = [dict(r, case_id=names[r['case_id']], group='、'.join(spaces.get(k,k) for k in r['holds']))
                        for r in data['results']]
            body += measurements(payloads, [('case_id','工况'),('group','舱组'),
                ('local_draft_m','局部吃水 / m'),('hold_payload_t','载荷 / t'),('minimum_t','下限 / t'),
                ('maximum_t','上限 / t'),('upper_margin_t','上限余量 / t'),('status','判定')])
        elif stage == 13:
            body += drawing_links(data, out)
        elif stage == 14:
            report = Path(data['report_file'])
            body += f'<p><a href="{relative_url(report, out)}">查看阻力、机桨候选和续航计算</a></p>'
            if engine := data.get('selected_engine'):
                body += table([{'主机':engine['model'], '选定最大持续功率 SMCR / kW':engine['smcr_kW'], '持续服务功率 CSR / kW':engine['csr_kW'],
                                '螺旋桨':data['selected_propeller']['id'],
                                '设计吃水 CSR 航速 / kn':data['design_csr']['speed_kn'],
                                '现配载续航 / 海里':(data.get('endurance') or {}).get('available_range_nm')}])
        elif stage == 15:
            report = Path(data['report_file'])
            eedi, cost = data['eedi'], data['cost']
            body += f'<p><a href="{relative_url(report, out)}">查看能效设计指数（EEDI）计算和建造概算</a></p>'
            body += '<p class="note">EEDI 仅用于计算和比较，不参与设计校核、方案筛选或寻优排序。</p>'
            body += table([{'EEDI 达到值 / g CO₂/(t·海里)': eedi['attained_g_t_nm'],
                            '第三阶段限值 / g CO₂/(t·海里)': eedi['required_g_t_nm'],
                            '相对限值偏差 / %': eedi['excess_percent'],
                            'EEDI 吃水依据': eedi['draft_basis'],
                            '建造概算 / 万元': cost['total_CNY']/10000,
                            '价格依据': cost['price_basis']}])
        if stage in notes:
            body += details('技术规格与设计依据', notes[stage])
        if links:
            opened = ' open' if not body else ''
            body += (f'<details class="source-files"{opened}><summary>结果文件（{len(links)}）</summary>'
                     f'<ul class="file-links">{"".join(links)}</ul></details>')
        sections[stage] = body
    if 15 in sections:
        sections[15] += ('<h3>附录　计算依据</h3><p>风浪校核的经验范围与母型处理见稳性计算书附录。'
                         '货舱载荷引用母型海上包络，纵向平衡检查剪力和弯矩末端残差。'
                         '结构许用值以母型参考为限。能效指标只作对照，不计入课程综合判定。</p>')
    review, matrix = course_review(ctx, freeboard, out)
    path = out/'report.html'
    ship_type = ctx.config.get('drawings', {}).get('technical_specification', {}).get('ship_type', '')
    title = name
    if '散货船' in ship_type and name.lower().endswith('dwt') and name[:-3].isdigit():
        title = f"{int(name[:-3]):,} DWT 散货船"
    path.write_text(document(title, '综合计算报告', sections, dimensions, actions,
                             overview=overview(ctx.data, review), extra_style=STYLE), encoding='utf-8')
    save_json(out/'results.json', {str(stage): data for stage, data in ctx.data.items() if stage != 1})
    write_csv(out/'stages.csv', inventory)
    return dict(report_file=str(path), result_file=str(out/'results.json'), stages=list(ctx.data),
                course_checks=matrix)
