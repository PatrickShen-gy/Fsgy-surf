"""固定船型下的成对配载和静水航次比较。"""
from copy import deepcopy
import csv
import math
from html import escape

import numpy as np
from scipy.optimize import linprog

from fsgy_surf.io.files import save_json, write_csv
from fsgy_surf.reporting.html import table
from report_layout import document
from fsgy_surf.workflow.pipeline import run_case
from voyage_endurance import calculate_endurance


def allocate(outputs, loading, density, transfer_limit, adjust_ballast=True):
    """以舱货增量、左右舷对称压载总增量和两端最小吃水余量为变量。"""
    dims = outputs[3]['dimensions']
    length = dims['lbp_m']
    limit = dims['scantling_draft_m']
    summer = outputs[2]['chosen']['summer_draft_m']
    lcf = outputs[5]['design_point']['LCA']
    states = {x['case_id']: x['calculated'] for x in outputs[8]['cases']}
    items = {x['case_id']: {i['geometry_id']: i for i in x['items'] if i.get('geometry_id')}
             for x in outputs[7]['cases']}
    updated = deepcopy(loading)
    changes = []
    for name, cargo in updated['cargo_plans'].items():
        pair = [x for x in updated['cases'] if x.get('cargo_plan') == name]
        if not pair or len(cargo) < 2:
            continue
        ids = [x['case_id'] for x in pair]
        holds = [r['geometry_id'] for r in cargo]
        bounds, tanks = [], []
        for row in cargo:
            item = items[ids[0]][row['geometry_id']]
            cap = item['net_capacity_m3']*item['density_t_m3']
            bounds.append((-min(row['mass_t'], transfer_limit), min(cap-row['mass_t'], transfer_limit)))
        for case in pair:
            cid = case['case_id']
            ballast = case.get('ballast', {})
            for port, fill in ballast.items():
                star = port[:-1]+'S'
                if not (adjust_ballast and port.endswith('_P') and 0 < fill < .98
                        and ballast.get(star) == fill):
                    continue
                mass = sum(items[cid][k]['mass_t'] for k in (port, star))
                tanks.append((case, port, star, mass/fill))
                bounds.append((-mass, (.98-fill)*mass/fill))
        # 每个货舱用绝对移货量辅助变量，等余量时优先少移货。
        n, m = len(cargo), len(bounds)
        eye = np.eye(m+n+1)
        rows, rhs = [], []
        for i in range(n):
            rows.extend([eye[i]-eye[m+i], -eye[i]-eye[m+i]])
            rhs.extend([0, 0])
        for cid in ids:
            s = states[cid]
            # 纵倾角增量 = 绕漂心的纵向矩增量 / 纵稳性恢复刚度。
            stiffness = s['DISP_t']*(s['KML_bodyZ_m']-s['KG_effective_m'])
            angle = sum(eye[j]*(items[cid][k]['LCG_m']-lcf) for j,k in enumerate(holds))/stiffness
            sink = np.zeros(len(eye))
            for j,(case,port,star,capacity) in enumerate(tanks, n):
                if case['case_id'] == cid:
                    x = np.mean([items[cid][k]['LCG_m'] for k in (port,star)])
                    angle += eye[j]*(x-lcf)/stiffness
                    sink += eye[j]/(density*s['WLA_horizontal_m2'])
            for x, draft in [(0, s['TA_m']), (length, s['TF_m'])]:
                rows.append(sink+(x-lcf)*angle+eye[-1])
                rhs.append(limit-draft)
            rows.append(sink+(length/2-lcf)*angle)
            rhs.append(summer-s['T_m'])
            for check in outputs[12]['results']:
                if check['case_id'] != cid:
                    continue
                delta = sum((eye[j] for j,k in enumerate(holds) if k in check['holds']), np.zeros(len(eye)))
                rows.extend([delta, -delta])
                rhs.extend([check['upper_margin_t'],check['lower_margin_t']])
        result = linprog(-eye[-1]+1e-7*eye[m:m+n].sum(axis=0),
                         A_ub=rows, b_ub=rhs, A_eq=[eye[:n].sum(axis=0)], b_eq=[0],
                         bounds=bounds+[(0,None)]*n+[(0,None)], method='highs')
        if not result.success:
            raise ValueError(f'{name} 配载线性初筛无解，检查舱容、移货限额和端部吃水')
        for j,row in enumerate(cargo):
            before = row['mass_t']
            row['mass_t'] += float(result.x[j])
            changes.append([name, holds[j], 't', before, row['mass_t']])
        for j,(case,port,star,capacity) in enumerate(tanks,n):
            fill = case['ballast'][port]
            value = min(.98, max(0., fill+float(result.x[j])/capacity))
            case['ballast'][port] = case['ballast'][star] = value
            changes.append([case['case_id'], port+' / '+star, '%', 100*fill, 100*value])
    return updated, changes

def read_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def voyage(ctx, days):
    power = ctx.data[14]
    engine = power['selected_engine']
    settings = ctx.config['powering']
    cases = {r['case_id']: r for r in ctx.data[7]['cases']}
    points = [(float(r['speed_kn']), float(r['brake_power_kW']))
              for r in read_rows(ctx.output(14)/'power_curves.csv') if r['condition'] == 'VOYAGE']
    points.append((power['endurance']['voyage_speed_kn'], engine['csr_kW']))
    rows = []
    for speed, kw in sorted(set(points)):
        if not engine['sfoc_curve'][0][0]*engine['smcr_kW'] <= kw <= engine['csr_kW']+1e-6:
            continue
        fuel = calculate_endurance(dict(speed_kn=speed, brake_power_kW=kw), engine,
                                   settings['endurance'], ctx.data[3]['compartments'],
                                   cases[settings['voyage_departure_case_id']],
                                   cases[settings['voyage_arrival_case_id']])
        main, aux = fuel['fuels']
        duration = fuel['voyage_duration_h']/24
        reason = []
        if duration > days:
            reason.append('超航期')
        if not fuel['meets_target'] or not all(r['tanks_meet_target'] for r in fuel['fuels']):
            reason.append('油量不足')
        rows.append({'航速 kn':speed, '制动功率 kW':kw, '航时 d':duration,
                     '重油 t':main['nominal_consumption_t'], '轻油 t':aux['nominal_consumption_t'],
                     '合计 t':sum(r['nominal_consumption_t'] for r in fuel['fuels']),
                     '重油余量 t':main['loading_margin_t'], '轻油余量 t':aux['loading_margin_t'],
                     '续航 n mile':fuel['available_range_nm'], '筛选':'、'.join(reason) or '通过'})
    best = min((r for r in rows if r['筛选']=='通过'), key=lambda r:r['合计 t'], default=None)
    return rows, best


def assess(ctx, settings):
    out = ctx.output(16)
    failures = []
    for filename in ('全船单项校核.csv','工况逐项校核.csv'):
        checks = read_rows(out/filename)
        if not checks:
            raise ValueError('营运优化需要完整的课程校核结果')
        failures.extend(r.get('编号','全船')+' '+r['项目']+' '+r['判定']
                        for r in checks if r['判定'] != '通过')
    drafts = {r['工况编号']:r for r in read_rows(out/'draft_checks.csv')}
    curves = {r['case_id']:r['curve'] for r in ctx.data[11]['cases']}
    rows = []
    for case in ctx.data[8]['cases']:
        key = case['case_id']
        s = case['calculated']
        rows.append({'工况':key,'艉吃水 m':s['TA_m'],'艏吃水 m':s['TF_m'],
                     '端部余量 mm':float(drafts[key]['结构吃水余量 / mm']),
                     '夏季余量 mm':float(drafts[key]['拟定夏季线余量 / mm']),
                     'GM m':s['GM_m'],'剪力峰值 t':max(map(abs, curves[key]['SF_t'])),
                     '弯矩峰值 t·m':max(map(abs, curves[key]['BM_tm']))})
        for field, option, direction in [('端部余量 mm','min_margin_mm',1), ('GM m','min_gm_m',1),
                                         ('剪力峰值 t','max_sf_t',-1), ('弯矩峰值 t·m','max_bm_tm',-1)]:
            if settings.get(option) is not None and direction*(rows[-1][field]-settings[option]) < 0:
                failures.append(f'{key} {field} 未满足 {settings[option]}')
    return rows, failures


def run_operations(ctx, folder=None):
    settings = ctx.config.get('operations', {})
    days = settings.get('max_days',50)
    limit = settings.get('transfer_t',150)
    if not all(isinstance(v,(int,float)) and math.isfinite(v) and v>0 for v in (days,limit)):
        raise ValueError('航期与每舱移货限额应为正数')
    for k in ('min_margin_mm','min_gm_m','max_sf_t','max_bm_tm'):
        v = settings.get(k)
        if v is not None and (not isinstance(v,(int,float)) or not math.isfinite(v) or v < 0):
            raise ValueError(f'{k} 应为非负数')
    if not all(i in ctx.data for i in range(2,17)) or not ctx.data[14]['endurance']:
        raise ValueError('营运优化需完成全流程和机桨续航计算')
    base, base_errors = assess(ctx, settings)
    folder = folder or ctx.result_root/'17_营运优化'
    cfg = deepcopy(ctx.config)
    for k in ('cache_dir','results_dir','operations'):
        cfg.pop(k,None)
    drawings = cfg['mother_ship']['drawings']
    for key, value in drawings.items():
        drawings[key] = str((ctx.case_dir/value).resolve())
    cfg['loading'], changes = allocate(ctx.data, cfg['loading'],cfg['environment']['water_density_t_m3'],
                                       limit, settings.get('adjust_ballast',True))
    if not changes:
        raise ValueError('至少需要一份含两个可调货舱的共享货单')
    trial = folder/'trial'
    trial.mkdir(parents=True,exist_ok=True)
    save_json(trial/'case.json', cfg)
    candidate = run_case(trial/'case.json')
    rows, failures = assess(candidate, settings)
    if len(candidate.data[8]['cases']) != len(ctx.data[8]['cases']):
        failures.append('候选工况数量与基准不一致')
    if candidate.data[3]['dimensions'] != ctx.data[3]['dimensions']:
        failures.append('船型尺度发生变化，需先固定设计方案')
    def score(group):
        return min(row['端部余量 mm'] for row in group)

    adopted = not failures and (bool(base_errors) or score(rows)>score(base)+1e-6)
    selected = candidate if adopted else ctx
    valid = adopted or not base_errors
    speed_rows, best = voyage(selected,days)
    if not valid:
        best = None
    delta = [dict(zip(['方案','舱位','单位','基准','候选'],r)) for r in changes]
    result = dict(adopted=adopted, baseline_errors=base_errors, trial_errors=failures,
                  baseline=base, trial=rows, changes=delta, max_days=days, best=best, speeds=speed_rows)
    save_json(folder/'operations.json',result)
    if valid:
        save_json(folder/'loading.json',selected.config['loading'])
    else:
        (folder/'loading.json').unlink(missing_ok=True)
    matrices = [('调载方案',delta),('基准工况',base),('候选工况',rows),('航速与油耗',speed_rows)]
    for name, group in matrices:
        write_csv(folder/(name+'.csv'), group)
    decision = '推荐候选配载' if adopted else ('保留基准配载' if valid else '两方案均未满足约束')
    body = f'<h3>{decision}</h3><p>各工况最小端部余量由 {score(base):.2f} mm 变为 {score(rows):.2f} mm。'
    body += '左右对称调水，出到港共享货单。采用课程校核口径，风浪适用范围见完整报告。EEDI 仅作比较。</p>'
    for label, reasons in [('基准',base_errors),('候选',failures)]:
        body += ''.join(f'<p>{label} · {escape(r)}</p>' for r in reasons)
    body += f'<p>航期上限 {days:g} d。在比油耗数据范围及持续功率内，按航次主辅机总耗油量最小选速。'
    if best:
        body += f"建议 {best['航速 kn']:.3f} kn，航时 {best['航时 d']:.2f} d，耗油 {best['合计 t']:.2f} t。"
    else:
        body += '无可行航次。'
    if best:
        csr = selected.data[14]['endurance']
        oil = sum(f['nominal_consumption_t'] for f in csr['fuels'])
        body += (f"对比同一配载的持续功率点，节油 {oil-best['合计 t']:.2f} t，"
                 f"航时增加 {best['航时 d']-csr['voyage_duration_h']/24:.2f} d。")
    body += '耗油列为名义消耗，油量余量已扣航行裕量和到港留油。航速比较不改变设计航速校核。</p>'
    body += ('<p>以满载出港状态估算航次油耗，配载复核采用规定到港剩油。'
             '若实际剩油改变，应按油舱更新重量和重心后复核到港浮态。</p>')
    for name, group in matrices:
        body += f'<h3>{name}</h3><p><a href="{name}.csv">下载数据表</a></p>'
        body += table([{k:round(v,5) if isinstance(v,float) else v for k,v in row.items()} for row in group])
    links = [('../16_综合报告/report.html','基准综合报告'),
             ('trial/results/16_综合报告/report.html','候选整船复核'),('operations.json','计算数据')]
    if valid:
        links.append(('loading.json','采用的装载表'))
    html = document(ctx.config['name'],'自动配载与营运优化',{7:body},ctx.data[3]['dimensions'],links)
    (folder/'index.html').write_text(html,encoding='utf8')
    print(f'{decision} · {folder / "index.html"}',flush=True)
    return result
