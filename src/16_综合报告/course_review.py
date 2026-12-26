"""按本次计算数据汇总课程设计校核，规范适用性单独列示。"""
from fsgy_surf.io.files import read_json, write_csv
from fsgy_surf.reporting.html import table


def verdict(checks):
    if any(value is False for value in checks):
        return '不通过'
    return '通过' if checks and all(checks) else '缺少数据'


def course_review(ctx, freeboard, out):
    data = ctx.data
    if not all(n in data for n in (7, 8, 9, 10, 11, 12)):
        return '', []
    lbp = data[3]['dimensions']['lbp_m']
    limits = {r['工况编号']:r for r in freeboard.get('conditions', [])}
    drafts = {r['case_id']:r for r in data[8].get('loading_summary', [])}
    summary = {r['case_id']:r for r in data[10]['summary']}
    loads = {r['case_id']:r for r in data[7]['cases']}
    beams = {r['case_id']:r['curve'] for r in data[11]['cases']}
    expected = {r['id'] for r in ctx.config['hold_loads']['envelopes']}
    records, matrix = [], []
    for case in data[8]['cases']:
        key, eq = case['case_id'], case['calculated']
        name = case.get('description') or key
        row = {'工况':name}
        results = []

        def add(label, met, basis, value):
            results.append(met)
            row[label] = verdict([met])
            records.append({'工况':name, '编号':key, '项目':label, '判据':basis, '结果':value, '判定':row[label]})

        items = [r for r in loads[key]['items'] if r.get('geometry_id')]
        margin = [r['net_capacity_m3']*r.get('maximum_fill_fraction',1.)-r['loaded_volume_m3']
                  for r in items if r.get('net_capacity_m3') is not None and r.get('loaded_volume_m3') is not None]
        add('舱容', min(margin)>=-1e-6 if margin and len(margin)==len(items) else None,
            '装载体积不超过净舱容乘装载率上限，容积舍入容差 0.000001 m³',
            f'最小余量 {min(margin):.6f} m³' if margin else '无舱容记录')
        add('浮态',eq['usable_small_angle_equilibrium'] and eq['positive_GM'] and eq['below_deck'],
            '平衡求解收敛，甲板未入水且修正初稳性高度为正', f"修正 GM {eq['GM_m']:.3f} m")
        draft = limits.get(key)
        add('吃水',draft['吃水初筛']=='满足' if draft else None, '船中较深舷不超过夏季线，艏艉不超过结构吃水',
            f"夏季线余量 {draft['拟定夏季线余量 / mm']:.2f} mm，结构吃水余量 {draft['结构吃水余量 / mm']:.2f} mm"
            if draft else '无载重线记录')
        for title, field, rule in [('艏吃水','forward_draft_reference_margin_m','不低于课程艏吃水参考值'),
                                   ('桨尖浸深','propeller_tip_immersion_m','静态桨尖位于水面以下')]:
            v = drafts.get(key,{}).get(field)
            add(title, (v>0 if title=='桨尖浸深' else v>=0) if v is not None else None, rule,
                f'{v:.4f} m' if v is not None else '无参考值')
        curves = [c for c in data[9]['cases'] if c['case_id']==key]
        both = {c['side'] for c in curves}=={'PS','SB'}
        points = [p for c in curves for p in c['points']]
        add('复原力臂', all(p['numerical_converged'] for p in points) if both and points else None,
            '两舷全部采样点求解收敛',f"{sum(p['numerical_converged'] for p in points)} / {len(points)} 点收敛")
        s = summary[key]
        for title, field, rule in [('基本稳性','basic_status','两舷基本衡准均满足'),
                                   ('课程风浪','course_weather_status','两舷基准角、三档假设角和 0°～35° 区间均通过')]:
            status = s.get(field)
            add(title, status=='pass' if both and status in ('pass','fail') else None, rule,
                f"修正 GM {s['GM_m']:.3f} m" if title=='基本稳性' else verdict([status=='pass' if both and status in ('pass','fail') else None]))
        holds = [r for r in data[12]['results'] if r['case_id']==key]
        complete = {r['envelope_id'] for r in holds}==expected and all(r['in_input_domain'] for r in holds)
        add('货舱载荷',all(r['status']=='范围内' for r in holds) if holds and complete else None,
            '单舱及相邻舱载荷均在母型海上包络范围内',
            f"{sum(r['status']=='范围内' for r in holds)} / {len(expected)} 项在范围内")
        # 残差用排水量和排水量乘船长归一化，仅衡量积分闭合精度。
        curve = beams[key]
        sf, bm = curve['SF_t'][-1], curve['BM_tm'][-1]
        residual = max(abs(sf),abs(bm)/lbp)/eq['DISP_t']
        add('纵向平衡',residual<=1e-6,'末端剪力除以排水量、末端弯矩除以排水量与垂线间长之积，绝对值均不超过百万分之一',
            f'末端剪力 {sf:.3g} t，弯矩 {bm:.4f} t·m，最大相对残差 {residual:.3g}')
        row['课程综合'] = verdict(results)
        matrix.append(row)

    checks = []
    def fixed(name, met, value):
        checks.append({'项目':name,'核对结果':value,'判定':verdict([met])})

    balance = data.get(5,{}).get('principal_particulars',{}).get('deadweight_balance')
    if balance:
        fixed('目标载重量', balance['status']=='balanced' and balance['scantling_deadweight_margin_t']>=-1e-4,
              f"目标 {balance['target_deadweight_t']:,.0f} t，结构吃水载重余量 {balance['scantling_deadweight_margin_t']:.2f} t")
    for r in freeboard.get('checks',[]):
        fixed(r['项目'],r['裕量']>=0,f"实际 {r['实际']:.3f}，要求不低于 {r['要求']:.3f}")
    if path := data.get(13,{}).get('arrangement_file'):
        layout = read_json(path)
        rooms = layout.get('rooms', [])
        if rooms:
            counts = {role:sum(r['count'] for r in rooms if r['role']==role)
                      for role in layout['berths_by_role']}
            fixed('铺位', counts=={'船长级':2,'高级船员':3,'中级船员':5,'初级船员':7,'普通船员':7,'领航员':1}
                  and len(set(r['id'] for r in rooms))==len(rooms), f"{len(rooms)} 间，共 {sum(counts.values())} 个铺位")
        gaps, cranes = layout['machinery_gaps'], layout['cranes']
        fixed('机舱布置',not any(g['overlap'] for g in gaps) if gaps else None,
              f"{len(gaps)} 对设备预留矩形，重叠 {sum(g['overlap'] for g in gaps)} 对")
        fixed('吊机覆盖',all(c['covers_hatches'] and c['axis_to_hatch_m']>0 for c in cranes) if cranes else None,
              f"{sum(c['covers_hatches'] for c in cranes)} / {len(cranes)} 台覆盖服务舱口")
    if power := data.get(14):
        engine = power.get('selected_engine')
        fixed('机桨匹配',bool(engine) and engine['layout_met'] and power['design_smcr']['blade_area_margin']>=0,
              engine['model'] if engine else '无适配组合')
        if engine:
            speed = power['design_csr']['speed_kn']
            fixed('设计航速',speed>=power['target_speed_kn'],f"{speed:.3f} kn，要求 {power['target_speed_kn']:g} kn")
            fuel = power.get('endurance')
            if fuel:
                shortage = sum(max(0.,-item['loading_margin_t']) for item in fuel['fuels'])
                spare = min(item['capacity_margin_t'] for item in fuel['fuels'])
                fixed('航程油量与舱容',shortage<=1e-6 and spare>=-1e-6,
                      f'分油种最小舱容余量 {spare:.2f} t，现配载需补油 {shortage:.2f} t')
            fixed('满载续航',fuel['meets_target'] if fuel else None,
                  f"{fuel['available_range_nm']:,.1f} 海里，要求 {fuel['target_distance_nm']:,.0f} 海里" if fuel else '缺少航程计算')
    if out is None:
        return records, checks
    write_csv(out/'工况逐项校核.csv',records)
    write_csv(out/'课程综合校核.csv',matrix)
    if checks:
        write_csv(out/'全船单项校核.csv',checks)
    passed = sum(r['课程综合']=='通过' for r in matrix)
    body = (f'<h3>课程综合校核</h3><p>{passed} / {len(matrix)} 个工况通过本表全部检查。'
            '艏吃水按相对参考值的余量核对，桨尖浸深按静态水线计算。各项判据及数值见逐项校核表。</p>'
            +table(matrix)+'<p><a href="工况逐项校核.csv">逐项判据与实算值</a> · '
            '<a href="课程综合校核.csv">工况汇总</a></p>'
            )
    if checks:
        body += ('<h3>全船单项校核</h3>'+table(checks)+'<p><a href="全船单项校核.csv">下载全船单项校核表</a>。'
                 '能效设计指数单列于第 15 节，不计入课程综合结论。</p>')
    return body, matrix
