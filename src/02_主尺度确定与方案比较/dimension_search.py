"""主尺度范围扫描、候选复算和非支配方案比较。"""
from itertools import product
from math import ceil, floor, isfinite, sqrt

import numpy as np

from principal_design import L, B, D, T, TS, LOA, weights, solve

AXES = (L, B, D, T, TS)
LABELS = ('垂线间长', '型宽', '型深', '设计吃水', '结构吃水')
OBJECTIVES = {'balanced':'综合均衡', 'cost':'建造成本最低', 'power':'设计航速制动功率最低',
              'fuel':'主机日油耗最低', 'parent':'母型改动最小'}
METRICS = {'cost_10k':'概算 / 万元', 'brake_kW':'制动功率 / kW', 'fuel_t_day':'日油耗 / t','change':'尺度相对变化合计'}


def bounds_for(source, seed, settings):
    ranges = settings.get('ranges', {})
    if not isinstance(ranges, dict) or set(ranges)-set(AXES):
        raise ValueError('寻优范围应按 LBP、B、D、T、Ts 填写。')
    bounds = {}
    for key, name, width in zip(AXES, LABELS, (.03, .02, .025, .02, .02)):
        center = source[key]*seed['scale']
        pair = ranges.get(key, [round(center*(1-width), 2), round(center*(1+width), 2)])
        if (not isinstance(pair, list) or len(pair) != 2
                or not all(type(x) in (int,float) and isfinite(x) and x > 0 for x in pair)
                or pair[0] > pair[1]):
            raise ValueError(f'{name}范围应为两个递增或相等的正数。')
        bounds[key] = pair
    return bounds


def metrics(rows, objective):
    # 制动功率与日油耗高度相关，每次只计入一个推进指标。
    propulsion = 'fuel_t_day' if objective == 'fuel' else 'brake_kW'
    return [k for k in ('cost_10k', propulsion, 'change') if all(row.get(k) is not None for row in rows)]


def rank(rows, objective):
    valid = [row for row in rows if not row['issues']]
    if not valid:
        return None
    keys = metrics(valid, objective)
    values = np.array([[row[k] for k in keys] for row in valid])
    spread = np.ptp(values, axis=0)
    norms = (values-values.min(axis=0))/np.where(spread > 0, spread, 1.)
    for row, point, norm in zip(valid, values, norms):
        row['pareto'] = not np.any(np.all(values <= point, axis=1) & np.any(values < point, axis=1))
        row['distance'] = sqrt(float(norm@norm))
    key = {'cost':'cost_10k', 'power':'brake_kW', 'fuel':'fuel_t_day', 'parent':'change', 'balanced':'distance'}[objective]
    return min((r for r in valid if r['pareto']), key=lambda r:(r[key], r['distance'], r['code']))


def optimize(ctx, base, physical, result):
    cfg = ctx.config
    sizing = cfg['design']['sizing']
    settings = sizing.get('search', {})
    if not isinstance(settings, dict):
        raise ValueError('design.sizing.search 应为对象。')
    objective = settings.get('objective', 'balanced')
    budget = settings.get('budget', 16)
    levels = settings.get('levels', 3)
    if objective not in OBJECTIVES or levels not in (3,5,7) or type(levels) is not int:
        raise ValueError('请检查推荐偏好及每轴采样数（3、5 或 7）。')
    if type(budget) is not int or not 1 <= budget <= 200:
        raise ValueError('网格复算上限应为 1～200 的整数。')
    if objective == 'cost' and not (cfg.get('design_assessment') or {}).get('cost'):
        raise ValueError('造价优先需要建造成本设置。')
    if (objective in ('power','cost','fuel') or 'max_power_kw' in settings) and not cfg.get('powering'):
        raise ValueError('功率或造价比较需要机桨匹配设置。')
    if objective == 'fuel' and not cfg['powering']['engine'].get('sfoc_curve'):
        raise ValueError('日油耗比较需要主机比油耗曲线。')
    if 'min_freeboard_mm' in settings and not cfg.get('hydrostatics', {}).get('freeboard'):
        raise ValueError('干舷余量限制需要干舷计算设置。')
    for key in ('max_power_kw','min_freeboard_mm'):
        if key in settings and (type(settings[key]) not in (float,int) or not isfinite(settings[key])
                                or settings[key] < 0 or key=='max_power_kw' and settings[key]==0):
            raise ValueError('干舷余量应非负，额定功率上限应为正。')
    source, seed, ref = result['source'], result['seed'], result['reference']
    bounds = bounds_for(source, seed, settings)
    by_cm = sizing.get('centimetre_design') and result['condition']=='summer'
    if by_cm:
        for key, (low, high) in bounds.items():
            if low != high:
                bounds[key] = [ceil(low*100-1e-8)/100, floor(high*100+1e-8)/100]
                if bounds[key][0] > bounds[key][1]:
                    raise ValueError('给定搜索范围内没有整厘米尺度，请扩大范围或将两端设为相同值。')
    # 指定吃水时以船长闭合载重量，夏季条件下固定五项尺度反求吃水。
    solve_length = result['condition'] != 'summer' and bounds[L][0] != bounds[L][1]
    axes = AXES[1:] if solve_length else AXES
    active = T if result['condition']=='design' else TS
    rho = cfg['environment']['water_density_t_m3']
    cb = ref['displacement_t']/(ref['density_t_m3']*source[L]*source[B]*source[TS])
    target = result['target_t']
    scan = []
    tested = set()
    seen = set()
    result['search'] = dict(bounds=bounds, objective=objective, levels=levels, budget=budget,
                            limits={k:settings[k] for k in ('min_freeboard_mm','max_power_kw','min_draft_margin_mm',
                                                            'max_sf_t','max_bm_tm') if k in settings},
                            solve_length=solve_length)

    def screen(values, stage):
        dims = dict(zip(axes, map(float, values)))
        if solve_length:
            dims[L] = sum(bounds[L])/2
        dims[LOA] = round(source[LOA]-source[L]+dims[L], 9)
        record = dict(stage=stage, **dims, status='未入选复算')
        scan.append(record)
        if not dims[T] <= dims[TS] < dims[D]:
            record['status'] = '吃水与型深冲突'
            return None
        mass = weights(ref, source, dims, cb)
        disp = rho*cb*dims[L]*dims[B]*dims[active]
        margin = disp-mass['lightweight_t']-target
        record['estimated_margin_t'] = margin
        # 近似模型仅决定复算次序，避免以母型方形系数直接否决边界方案。
        change = sum(abs(dims[k]/source[k]-1) for k in AXES)
        penalty = abs(margin/target-.01) if result['condition']=='summer' else abs(margin/target)
        size = mass['lightweight_t']/ref['displacement_t']
        slender = dims[B]/dims[L]
        return dims, record, (penalty*2+change, penalty+size, penalty+slender, change)

    def evaluate(pool, limit):
        # 分别保留接近载重、低重量、细长船和小改动候选，交替取样。
        orders = [sorted(pool, key=lambda entry:entry[2][i]) for i in range(4)]
        for batch in zip(*orders):
            for dims, record, _ in batch:
                if len(tested) >= limit:
                    return
                signature = tuple(round(dims[k], 8) for k in axes)
                if signature in tested:
                    continue
                tested.add(signature)
                code = f'P{len(tested):03}'
                print(f'[02.{code}] 复算 {len(tested)}/{budget}', flush=True)
                record['code'] = code
                fixed = {} if solve_length else dict(dims)
                try:
                    row = solve(code, base, cfg, fixed, [L] if solve_length else [], physical,
                                seed, result['history'], start=dims)
                except ValueError as error:
                    row = dict(code=code, dimensions=dims, issues=[str(error)])
                actual = row['dimensions']
                if not bounds[L][0]-1e-8 <= actual[L] <= bounds[L][1]+1e-8:
                    row['issues'].append('垂线间长超出范围')
                if ('min_freeboard_mm' in settings
                        and row.get('freeboard_margin_mm', -np.inf) < settings['min_freeboard_mm']):
                    row['issues'].append('干舷余量未达到设定值')
                if 'max_power_kw' in settings and row.get('smcr_kW', np.inf) > settings['max_power_kw']:
                    row['issues'].append('未满足额定功率上限')
                if objective == 'fuel' and 'fuel_t_day' not in row and not row['issues']:
                    row['issues'].append('主机负荷超出比油耗曲线')
                row['stage'] = record['stage']
                result['rows'].append(row)
                record['status'] = next(iter(row['issues']), '通过已算项')

    def add(values, stage, pool):
        values = [round(float(v), 2) if by_cm and bounds[k][0]!=bounds[k][1] else float(v)
                  for k,v in zip(axes,values)]
        key = tuple(round(v, 8) for v in values)
        if key in seen:
            return
        seen.add(key)
        entry = screen(values, stage)
        if entry:
            pool.append(entry)

    pool = []
    add([np.clip(source[k], *bounds[k]) for k in axes], '母型基准', pool)
    # 用母型横剖面和单向缩放方案补充稀疏网格，给局部搜索提供起点。
    anchors = []
    if not solve_length:
        for varied in [(L,), (L,B), (B,)]:
            dims = [round(source[k]*seed['scale'], 2) if k in varied else source[k] for k in axes]
            add([np.clip(v, *bounds[k]) for k,v in zip(axes,dims)], '母型改型', anchors)
        evaluate(anchors, min(len(anchors), budget//4))
        pool.extend(anchors)
    grids = [np.linspace(*bounds[k], levels) for k in axes]
    for values in product(*grids):
        add(values, '范围扫描', pool)
    evaluate(pool, max(1, budget*3//4))
    best = rank(result['rows'], objective)
    if best and len(tested) < budget:
        local = []
        for key in axes:
            lo, hi = bounds[key]
            center = best['dimensions'][key]
            half_step = (hi-lo)/(2*(levels-1))
            local.append(np.clip([center-half_step,center,center+half_step],lo,hi))
        near = []
        for values in product(*local):
            add(values, '局部细化', near)
        evaluate(near, budget)
    evaluate(pool, budget)
    best = rank(result['rows'], objective)
    result['chosen'] = best
    result['recommended'] = best['code'] if best else None
    result['search'].update(scanned=len(scan), evaluated=len(tested),
                            feasible=sum(not r['issues'] for r in result['rows']))
    return scan


def search_summary(result):
    from fsgy_surf.reporting.html import table
    info = result['search']
    best = result['chosen']
    valid = [r for r in result['rows'] if not r['issues']]
    front = [r for r in valid if r['pareto']]
    body = (f'<h3>寻优结果</h3><p>扫描 {info["scanned"]} 组，网格复算 {info["evaluated"]} 组，'
            f'{len(valid)} 组通过初筛，{len(front)} 组位于 Pareto 前沿。'
            f'推荐偏好为{OBJECTIVES[info["objective"]]}。</p>')
    limits = info.get('limits', {})
    if limits:
        rules = []
        if 'min_freeboard_mm' in limits:
            rules.append(f'夏季干舷余量 ≥ {limits["min_freeboard_mm"]:g} mm')
        if 'max_power_kw' in limits:
            rules.append(f'主机额定功率 ≤ {limits["max_power_kw"]:g} kW')
        for key,label,unit in [('min_draft_margin_mm','结构吃水余量 ≥','mm'),
                               ('max_sf_t','绝对剪力 ≤','t'), ('max_bm_tm','绝对弯矩 ≤','t·m')]:
            if key in limits:
                rules.append(f'整船复核时{label} {limits[key]:g} {unit}')
        body += '<p>'+'，'.join(rules)+'。</p>'
    failures = {}
    for row in result['rows']:
        if row['issues']:
            reason = row['issues'][0]
            failures[reason] = failures.get(reason, 0)+1
    if 'reviews' in result:
        from candidate_review import review_html
        body += review_html(result['reviews'])
        if not best:
            return body+'<p>本轮复核方案均未通过，未选定方案。详见上表。</p>'
    if best:
        body += table([{'采用':best['code'], '总长 / m':best['dimensions'][LOA],
                        **{label+' / m':best['dimensions'][key] for key,label in zip(AXES,LABELS)},
                        '拟定夏季吃水 / m':best['summer_draft_m']}])
        keys = metrics(valid, info['objective'])
        body += table([{'方案':r['code']+('（采用）' if r['code']==best['code'] else ''),
                        **{METRICS[k]:r[k] for k in keys}, '夏季干舷余量 / mm':r.get('freeboard_margin_mm'),
                        '舱容余量 / m³':r.get('capacity_margin_m3'), '归一化距离':r['distance']}
                       for r in sorted(front, key=lambda r:r['distance'])])
        if len(keys) > 1 and len(valid) > 1:
            body += tradeoff(valid, best, keys[0], keys[1])
        body += ('<p class="note">功率和主机日油耗均按设计吃水、目标航速计算。日油耗按制动功率和负荷对应的比油耗换算。'
                 '前沿方案在全部参评指标上不受其他方案支配。综合均衡按各指标在可行方案中的'
                 '最小值和最大值归一化，选取到各项最小值组合的欧氏距离最短者。尺度变化按五项相对变化绝对值求和。</p>')
    else:
        body += '<p class="note">本轮没有通过初筛的方案。请查看淘汰原因，调整搜索范围、复算上限或约束。</p>'
    if failures:
        body += '<h3>复算未通过原因</h3>'+table([{'首项原因':reason, '方案数':count}
                                            for reason,count in failures.items()])
    body += '<h3>搜索范围</h3>'+table([{'主尺度':label, '下限 / m':info['bounds'][key][0],
            '上限 / m':info['bounds'][key][1]} for key,label in zip(AXES,LABELS)])
    return body+('<p>固定吃水时迭代垂线间长以满足载重量。' if info['solve_length'] else '<p>各候选采用给定的五项尺度。')+(
        '总长按母型艏艉伸出总量确定。近似估算用于挑选复算点，最终排序只使用已复算的可行方案。</p>')


def tradeoff(rows, best, xkey, ykey):
    def axis(key, start, span):
        values = [row[key] for row in rows]
        low, high = min(values), max(values)
        return low, high, lambda v: start+span*((v-low)/(high-low) if high>low else .5)

    x0, x1, x = axis(xkey, 102, 530)
    y0, y1, y = axis(ykey, 255, -209)
    svg = ['<figure class="plot"><figcaption>方案分布 · 实心为前沿方案，方框为采用方案</figcaption>',
           '<svg viewBox="0 0 710 320" role="img" aria-label="复算方案分布图">',
           f'<text x="12" y="20">{METRICS[ykey]}</text><text x="365" y="313" text-anchor="middle">{METRICS[xkey]}</text>']
    for key, low, high, position in [(xkey,x0,x1,x),(ykey,y0,y1,y)]:
        for tick in np.linspace(low, high, 5 if high>low else 1):
            v = position(tick)
            if key == xkey:
                svg.append(f'<path class="plot-grid" d="M{v} 46V255"/><text x="{v}" y="282" text-anchor="middle">{tick:.6g}</text>')
            else:
                svg.append(f'<path class="plot-grid" d="M102 {v}H632"/><text x="90" y="{v+5}" text-anchor="end">{tick:.6g}</text>')
    for row in sorted(rows, key=lambda r:(r['pareto'], r['code']==best['code'])):
        a,b = x(row[xkey]),y(row[ykey])
        fill = 'var(--accent)' if row['pareto'] else 'var(--paper)'
        svg.append(f'<circle cx="{a}" cy="{b}" r="5" fill="{fill}" stroke="var(--accent)" stroke-width="2">'
                   f'<title>{row["code"]} · {row[xkey]:.6g} / {row[ykey]:.6g}</title></circle>')
        if row['code']==best['code']:
            svg.append(f'<rect x="{a-10}" y="{b-10}" width="20" height="20" fill="none" stroke="var(--curve1)" stroke-width="2"/>'
                       f'<text x="{a+12}" y="{b-10}">{row["code"]}</text>')
    return ''.join(svg)+'</svg></figure>'
