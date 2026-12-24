"""完整稳性计算报告。"""
from html import escape

from fsgy_surf.reporting.html import chart, table
from report_layout import document, relative_url


STATUS = {'pass':'通过', 'fail':'不满足', 'pending':'判定依据不完整'}
SIDE = {'PS':'左舷', 'SB':'右舷'}


def rule_result(record):
    status = record.get('weather_status', record.get('status'))
    if status=='pending' and ('范围外试算' in record.get('weather_method','') or
                              (record.get('outside_empirical_range') and record.get('roll_to_windward_deg') is None)):
        return '经验式范围外，缺认可横摇角'
    return STATUS[status]


def judgment(met):
    return '缺少判定数据' if met is None else '满足' if met else '不满足'


def summary_table(rows):
    return table([{'工况':r['description'], '排水量 / t':r['displacement_t'],
                   '艏吃水 / m':r['forward_draft_m'], '艉吃水 / m':r['aft_draft_m'],
                   '修正 GM / m':r['GM_m'], '首个进水角 / °':r['flooding_angle_deg'],
                   '进水开口编号':r['first_opening'], '基本 KG 限值 / m':r['KG_limit_basic_m'],
                   '基本衡准':STATUS[r['basic_status']], '课程风浪':STATUS[r.get('course_weather_status','pending')],
                   '课程稳性综合':STATUS[r.get('course_stability_status','pending')]} for r in rows])


def weather_rows(cases):
    for row in cases:
        w = row['wind']
        for check in row['weather_checks']:
            yield {'工况':row['description'], '工况编号':row['case_id'], '舷侧':SIDE[row['side']],
                   '计算方式':check['kind'], '横摇角 / °':check['roll_to_windward_deg'],
                   '稳倾角 / °':w['steady_angle_deg'], '稳倾限值 / °':w['steady_limit_deg'],
                   '稳倾判定':judgment(w['steady_angle_met']), '稳态风倾力臂 / m':w['lw1_m'],
                   '阵风倾侧力臂 / m':w['lw2_m'], '迎风极限位置 / °':check['windward_extreme_deg'],
                   '阵风第一交点 / °':w['gust_first_intersection_deg'], '积分上限 / °':w['integration_limit_deg'],
                   '迎风舷进水':'是' if check['windward_downflooding'] else '否',
                   '面积 a / m·rad':check['area_a_mrad'], '面积 b / m·rad':check['area_b_mrad'],
                   '面积比 b/a':check['ratio_b_a'], '该角度校核':STATUS[check['status']],
                   '临界横摇角 / °':w['max_admissible_roll_deg'], '规范判定':rule_result(w), '区间最小面积比':w['interval_min_ratio'],
                   '临界角减35度 / °':w['interval_margin_deg'], '区间校核':STATUS[w['interval_status']],
                   '公式适用范围说明':'、'.join(w['outside_empirical_range']) or '范围内'}


def weather_summary(result):
    if not any(r['wind'] for r in result['cases']):
        return ''
    rows = []
    bounds = []
    for s in result['summary']:
        sides = [r for r in result['cases'] if r['case_id']==s['case_id']]
        row = {'工况':s['description'], '基准角 / °':sides[0]['weather_checks'][0]['roll_to_windward_deg']}
        for index, label in enumerate(('基准','25°','30°','35°')):
            checks = [r['weather_checks'][index] for r in sides]
            ratios = [c['ratio_b_a'] for c in checks]
            row[label+' b/a'] = (min(ratios) if None not in ratios else
                '进水' if any(c['windward_downflooding'] for c in checks) else '无有效面积比')
        row.update({'基准计算':STATUS[s['weather_calculated']], '保守角校核':STATUS[s['conservative_status']],
                    '课程风浪':STATUS[s['course_weather_status']]})
        rows.append(row)
        winds = [r['wind'] for r in sides]
        def minimum(key):
            values = [w[key] for w in winds]
            return min(values) if None not in values else None
        bounds.append({'工况':s['description'], '临界横摇角 / °':minimum('max_admissible_roll_deg'),
                       '角度余量 / °':minimum('interval_margin_deg'), '最小力臂差 / m':minimum('interval_min_derivative_m'),
                       '区间最小面积比':minimum('interval_min_ratio'), '区间判定':STATUS[s['interval_status']],
                       '课程风浪校核':STATUS[s['course_weather_status']]})
    return ('<h3>风浪衡准与保守横摇角校核</h3>'
            '<p>下表取各工况已计算舷侧中较小的面积比。</p>'
            '<div class="formula">K = b / a ≥ 1</div>'
            '<p>横摇幅值从稳态风倾位置向迎风舷量取。25°、30°、35° 为课程补充假设，逐角重算迎风端点和面积，'
            '三个角度均满足稳倾和面积要求且迎风舷未进水时，保守角校核记为满足。该结果不替代规范判定。</p>'
            +table(rows)+'<h3>连续横摇角区间校核</h3>'
            '<p>课程校核区间为 0° 至 35°。程序在迎风端点的移动范围内检查复原力臂曲线的端点和全部驻点。'
            '阵风力臂与复原力臂的最小差值非负时，面积 a 随幅值增大而不减，面积 b 保持不变。'
            '在未发生进水的区间内，35° 对应最小面积比。角度余量为临界横摇角减去 35°。</p>'
            '<p>课程风浪校核同时考查基准角、三档假设角和连续区间。</p>'
            +table(bounds))


def area_plot(row):
    segments = row['area_diagram']
    if not segments:
        return ''
    w = row['wind']
    left, right = segments[0][0][0], segments[1][-1][0]
    low = min(0., min(y for part in segments for _,y in part))
    high = max(w['lw2_m'], max(y for part in segments for _,y in part))
    def x(angle):
        return 80+620*(angle-left)/(right-left)
    def y(lever):
        return 245-205*(lever-low)/(high-low)
    gust = y(w['lw2_m'])
    svg = ['<figure class="plot"><figcaption>基准横摇角下的风浪衡准面积</figcaption>',
           '<svg viewBox="0 0 780 316" role="img" aria-label="迎风侧亏损面积 a 和背风侧剩余面积 b">',
           '<text x="10" y="23">力臂 / m</text>']
    for i in range(5):
        level = low+(high-low)*i/4
        svg.append(f'<path class="plot-grid" d="M80 {y(level)}H700"/>'
                   f'<text x="72" y="{y(level)+5}" text-anchor="end">{level:.2f}</text>')
    for part, color in zip(segments, ('#5687d6','#39a799')):
        pts = ' '.join(f'{x(a):.2f},{y(v):.2f}' for a,v in part)
        svg.append(f'<polygon points="{x(part[0][0])},{gust} {pts} {x(part[-1][0])},{gust}" fill="{color}" opacity=".38"/>'
                   f'<polyline points="{pts}" stroke="currentColor" stroke-width="2" fill="none"/>')
    svg.append(f'<path d="M80 {gust}H700" stroke="var(--accent)" stroke-dasharray="7 4" stroke-width="2"/>'
               f'<path class="plot-axes" d="M80 40V245H700 M{x(0)} 40V245"/>')
    for a in (left,segments[0][-1][0],right):
        svg.append(f'<text x="{x(a)}" y="269" text-anchor="middle">{a:.2f}°</text>')
    svg.append('<text x="390" y="301" text-anchor="middle">横倾角（迎风为负，背风为正）</text></svg>'
               '<p>实线为复原力臂曲线，虚线为阵风倾侧力臂。左侧蓝色区域为面积 a，右侧绿色区域为面积 b。'
               '三个角度依次为迎风极限位置、阵风第一交点和积分上限。</p></figure>')
    return ''.join(svg)


def wind_table(r):
    if not r['wind']:
        return '<p>当前算例未指定风浪衡准输入。</p>'
    w = r['wind']
    body = ''
    body += table([{'投影面积 / m²':w['profile']['area_m2'], '受风力臂 / m':w['profile']['lever_m'],
                    '风压力臂 / m':w['lw1_m'], '阵风力臂 / m':w['lw2_m'],
                    '宽吃水比 B/d':w['beam_draft_ratio'], '相对重心高度 KG/d − 1':w['kg_draft_minus_one'],
                    '横摇周期 / s':w['roll_period_s'], '基准横摇角 / °':r['weather_checks'][0]['roll_to_windward_deg']}])
    body += table([{'稳倾角 / °':w['steady_angle_deg'], '稳倾限值 / °':w['steady_limit_deg'],
                   '稳倾判定':judgment(w['steady_angle_met']), '阵风第一交点 / °':w['gust_first_intersection_deg'],
                   '积分上限 / °':w['integration_limit_deg'], '临界横摇角 / °':w['max_admissible_roll_deg'],
                   '基准角校核':STATUS[r['weather_checks'][0]['status']]}])
    rows = [{'计算方式':'基准角' if c is r['weather_checks'][0] else c['kind'], '横摇角 / °':c['roll_to_windward_deg'], '迎风极限位置 / °':c['windward_extreme_deg'],
             '面积 a / m·rad':c['area_a_mrad'], '面积 b / m·rad':c['area_b_mrad'], '面积比 b/a':c['ratio_b_a'],
             '该角度校核':'迎风舷进水' if c['windward_downflooding'] else STATUS[c['status']]}
            for c in r['weather_checks']]
    return body+table(rows[:4])+area_plot(r)


def write_report(ctx, result):
    out = ctx.output(10)
    body = '<h3>工况结论</h3>'+summary_table(result['summary'])
    body += weather_summary(result)
    body += ('<h3>计算约定</h3><p>主船体各横倾角保持排水量和自由纵倾平衡。复原力臂的自由液面修正量按下式计算。</p>'
             '<div class="formula">δGZ = (FSM / Δ) × sin φ</div>'
             '<p>FSM 为自由液面力矩，Δ 为排水量，φ 为横倾角。KG 限值按固定浮力曲线求得，仅用于本工况基本衡准。</p>')
    if any(r['FSM_operational_additions_tm'] for r in result['cases']):
        body += '<p>消耗液体计入同类舱最不利单舱或舱对的自由液面力矩，与工况实配值取较大者。</p>'
    pressure = (ctx.config['criteria'].get('weather') or {}).get('pressure_N_m2',504.)
    body += ('<p>复原力矩使用闭合主船体，艏艉楼和上层建筑参与受风投影。'
             '首个不能风雨密关闭且可引起渐进进水的开口确定进水角。'
             f'风浪衡准按 {pressure:g} Pa 基准风压。</p>')
    body += ('<p>经验式的适用条件为宽吃水比小于 3.5、相对重心高度介于 −0.3 与 0.5 之间、横摇周期小于 20 s。'
             '稳倾角不超过 16° 和甲板边缘入水角的 80% 两者中的较小值。阵风倾侧力臂按稳态风倾力臂的 1.5 倍取值。</p>'
             '<div class="formula">迎风极限位置 = 稳态风倾角 − 迎风横摇角</div>'
             '<p>从迎风极限位置到阵风第一交点，阵风力臂大于复原力臂的积分为面积 a。由第一交点至积分上限，复原力臂大于阵风力臂的积分为面积 b。</p>'
             '<p>积分上限取进水角、50° 和阵风第二交点角中的最小值。临界横摇角取面积平衡与迎风舷进水两项限制中的较小值。'
             '积分使用弧度，图表角度以度表示。PS 表示左舷，SB 表示右舷。</p>')
    curves = {c['curve_id']:c for c in ctx.data[9]['cases']}
    for s in result['summary']:
        body += f'<h3>{escape(s["description"])}（{escape(s["case_id"])}）</h3>' 
        rows = [r for r in result['cases'] if r['case_id'] == s['case_id']]
        series = []
        for r in rows:
            points = [p for p in curves[r['curve_id']]['points'] if p['angle_deg'] <= r['GZ_valid_to_deg']]
            series.append((SIDE[r['side']], [p['angle_deg'] for p in points], [p['GZ_m'] for p in points]))
        if rows[0]['wind']:
            end = max(r['GZ_valid_to_deg'] for r in rows)
            for key,label in [('lw1_m','风压'),('lw2_m','阵风')]:
                value = rows[0]['wind'][key]
                series.append((label,[0.,end],[value,value]))
        body += chart('进水限制内的 GZ 曲线', series, '横倾角 / °', '复原力臂 / m')
        for r in rows:
            body += f'<h4>{SIDE[r["side"]]}校核</h4>'
            body += table([{'工况自由液面力矩 / t·m':r['FSM_loading_tm'],
                            '校核自由液面力矩 / t·m':r['FSM_tm'], '自由液面修正 / m':r['KG_correction_m'],
                            '甲板边缘入水角 / °':r['deck_edge_immersion_deg'],
                            '进水角 / °':r['flooding_angle_deg'], '限制开口':r['first_opening'],
                            '基本 KG 限值 / m':r['KG_limit_basic_m'], '控制项':next((c['name'] for c in r['basic_checks'] if c['criterion']==r['KG_limit_controlling']), '—')}])
            body += table([{'衡准':c['name'],'结果':c['actual'],'限值':c['required'],
                            '单位':c['unit'],'判断':judgment(c['met'])} for c in r['basic_checks']])
            body += wind_table(r)
    body += '<h3>附录　横摇角与计算依据</h3>'
    body += '<p>母型装载手册第 29 页列出经验式，第 106、226 页在宽吃水比偏大、相对重心偏低时仍列 IMOWEATH 面积比 3.449、3.063。手册未列这两个角度的确定过程。</p>'
    body += '<p>按 MSC.267(85) A/2.3.5 区分经验数据范围。压载卸货后吃水减小，B/d 增大。隔舱重货集中在底部，KG/d−1 降低。课程计算保留实际重心比，表外系数取端值，另查 0°～35°。规范适用性另列如下。</p>'
    body += table([{'工况':r['description'],'原因':r['weather_basis'],'规则判定':rule_result(r)}
                   for r in result['summary'] if 'weather_basis' in r])
    body += ''.join(f'<p>{escape(result[k])}</p>' for k in ('opening_basis','windage_basis') if result[k])
    other = [row for row in weather_rows(result['cases']) if row['计算方式']=='敏感性分析']
    if other:
        body += '<h3>附录　其他角度敏感性</h3>'+table([
            {k:q[k] for k in ('工况编号','舷侧','横摇角 / °','面积比 b/a','迎风舷进水','该角度校核')} for q in other])
    body += ('<h3>规则依据</h3><p><a href="https://wwwcdn.imo.org/localresources/en/'
             'KnowledgeCentre/IndexofIMOResolutions/MSCResolutions/MSC.267%2885%29.pdf#page=13">'
             '《2008 年国际完整稳性规则》第 2.2 至 2.3 节</a></p>')
    path = out/'intact_stability.html'
    links = [('criteria.csv','工况汇总'),('basic_checks.csv','基本衡准'),
             ('openings.csv','开口进水'),('weather.csv','风浪衡准'),
             (relative_url(ctx.output(9)/'gz_curves.csv',out),'GZ 数据')]
    if any(r['wind'] for r in result['cases']):
        links.append(('风浪衡准逐舷校核.csv','风浪衡准逐舷校核明细'))
    path.write_text(document(ctx.config.get('name',ctx.case_dir.name),'完整稳性计算',
                             {10:body},ctx.data[3]['dimensions'],links),encoding='utf-8')
    return path
