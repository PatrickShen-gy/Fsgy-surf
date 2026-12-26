"""02 载重量系数初估、诺曼修正和三维船型方案比选。"""
from copy import deepcopy
from html import escape
from types import SimpleNamespace

import numpy as np
from fsgy_surf.config.design import resolve_dimensions, lightweight_value, summer_design_draft
from fsgy_surf.io.files import save_json, write_csv
from fsgy_surf.reporting.html import table
from report_layout import document
from cad_reconstruction import prepare_hull, map_hull, compartment_layout, make_compartments, raised_parts
from hydrostatics_calculation import HydrostaticCalculator
from bonjean_calculation import MeshSlicer
from freeboard import freeboard_values
from holtrop_resistance import HoltropResistance, hull_inputs
from powering import select_pair, speed_grid
from construction_cost import estimate_cost
from weight_cg_calculation import aggregate, grouped_lightship

L, B, D, T, TS, LOA = 'lbp_m', 'beam_m', 'depth_m', 'design_draft_m', 'scantling_draft_m', 'loa_m'
NAMES = {'A':'相似缩放','B':'调整船长和型宽','C':'仅调整船长','D':'仅调整型宽','E':'自定义约束','M':'手动输入'}
MODES = {'manual':'手动输入','approx':'近似估算','semi':'半自动锁定','auto':'全自动寻优'}


def scheme_name(code):
    return NAMES.get(code, '寻优候选')

CONDITIONS = {'summer':'拟定夏季吃水','design':'设计吃水','scantling':'结构吃水'}


def initial(ref, target):
    keys = ('displacement_t','steel_t','outfit_t','machinery_t','density_t_m3')
    if any(not ref.get(k) or ref[k] <= 0 for k in keys) or target <= 0:
        raise ValueError('母型排水量、分项重量、水密度和目标载重量均须为正。')
    delta = ref['displacement_t']
    steel, outfit, machinery = (ref[k] for k in ('steel_t','outfit_t','machinery_t'))
    eta = 1-(steel+outfit+machinery)/delta
    if not 0 < eta < 1:
        raise ValueError('请检查母型排水量、分项重量及水密度。')
    norman = 1/(1-(steel+2*(outfit+machinery)/3)/delta)
    return dict(eta=eta, delta_t=target/eta, scale=(target/(eta*delta))**(1/3), norman=norman)


def weights(ref, source, dims, cb):
    cb0 = ref['displacement_t']/(ref['density_t_m3']*source[L]*source[B]*source[TS])
    l, b, d, ts = [dims[key]/source[key] for key in (L,B,D,TS)]
    steel = ref['steel_t']*l**1.878*b**.695*d**(-.189)*ts**.158*(cb/cb0)**.197
    outfit = ref['outfit_t']*l*b
    machinery = ref['machinery_t']
    return dict(steel_t=steel, outfit_t=outfit, machinery_t=machinery,
                lightweight_t=steel+outfit+machinery)


def dimensions(source, fixed, varied, factor):
    dims = {k:source[k] for k in (L,B,D,T,TS)}
    for k in varied:
        dims[k] = round(source[k]*factor, 2)
    dims.update(fixed)
    if LOA not in fixed:
        dims[LOA] = round(source[LOA]*dims[L]/source[L], 2) if D in varied else source[LOA]-source[L]+dims[L]
    return dims


def scale_layout(config, dims):
    """以原布置坐标为基准同步液舱、设备和开口，重量和设备额定参数保持独立。"""
    anchor = config['design']['sizing'].get('layout_reference_m')
    if not anchor:
        return
    sx, sy, sz = [dims[k]/v for k,v in zip((L,B,D),anchor)]
    if (sx,sy,sz) == (1.,1.,1.):
        return
    spaces = config.get('compartments', {})
    for tank in spaces.get('tanks', []):
        tank['x_m'] = [x*sx for x in tank['x_m']]
        for key in ('profile_m','fore_profile_m'):
            if key in tank:
                tank[key] = [[y*sy,z*sz] for y,z in tank[key]]
    for key in spaces.get('side_ballast_tops_m', {}):
        spaces['side_ballast_tops_m'][key] *= sz
    for item in config.get('drawings',{}).get('arrangement',{}).get('machinery',[]):
        for key, scale in [('x_m',sx),('y_m',sy)]:
            item[key] = [v*scale for v in item[key]]
    criteria = config.get('criteria',{})
    for item in criteria.get('openings',[]):
        item['x_m'] *= sx
        item['y_m'] *= sy
        item['z_m'] += dims[D]-anchor[2]
    for box in criteria.get('weather',{}).get('deckhouse_boxes_m',[]):
        box[:2] = [x*sx for x in box[:2]]
        box[2:] = [z+dims[D]-anchor[2] for z in box[2:]]
    loading = config.get('loading') or {}
    groups = [loading.get('lightweight_components',[]), *loading.get('supply_states',{}).values()]
    for group in groups:
        for item in group:
            if 'LCG_m' in item:
                item['LCG_m'] *= sx
            if 'span_m' in item:
                item['span_m'] = [x*sx for x in item['span_m']]


def apply_design(config, result):
    # 缓存命中与首次计算都要传递同样的参数，不回写输入文件。
    if result['mode']=='manual':
        return
    row = result['chosen']
    if row is None:
        if any(t not in ('input','principal_design','report') for t in config['tasks']):
            raise ValueError('无满足当前约束的采用方案，请查看 02_主尺度确定与方案比较/principal_design.html。')
        return
    design = config['design']
    design['target_dimensions'] = row['dimensions'].copy()
    design['target_parameters'] = {'lightweight_t':row['lightweight_t']}
    parts = None
    if design['sizing'].get('weight_groups'):
        parts = grouped_lightship(config, row['dimensions'], row)
    scale_layout(config, row['dimensions'])
    if parts:
        config['loading']['lightweight_components'] = parts
    cost = config.get('design_assessment',{}).get('cost')
    if cost:
        cost.update(steel_mass_t=row['steel_t'], steel_mass_basis='02 阶段母型钢料比例式，按结构吃水实算方形系数修正')


def trial_hull(base, dims, config, physical):
    outer, deck, rings, _ = map_hull(base, dims)
    env = config['environment']
    kernel = HydrostaticCalculator(outer, base.hydro_faces, physical, lbp=dims[L], beam=dims[B],
                 xref=dims[L]/2, rho=env['water_density_t_m3'], shell_thickness=env['hydro_shell_thickness_mm']/1000)
    mesh = dict(outer_vertices=outer, hydro_faces=base.hydro_faces, deck_edge=deck)
    slicer = MeshSlicer(outer, base.hydro_faces)
    return SimpleNamespace(config=config, data={3:dict(dimensions=dims)}, rings=rings,
                           hydro=lambda:kernel, geometry=lambda:mesh, slicer=lambda:slicer)


def check_loads(row, loading, shape, holds):
    """按第 07 阶段的质量、密度及净舱容口径，检查已给定的各工况配载。"""
    from mesh_utils import volume_centroid
    from subdivision import tank_mesh

    ratios = shape.get('net_volume_ratios', {})
    purposes = shape.get('purposes', {})
    volumes = {h['id']:h['checks']['signed_volume_m3']*ratios.get('cargo', 1.) for h in holds}
    for tank in shape.get('tanks', []):
        aft = np.asarray(tank['profile_m'], float)
        fore = np.asarray(tank.get('fore_profile_m', aft), float)
        volume, _ = volume_centroid(*tank_mesh(*tank['x_m'], aft, fore))
        for suffix in ('_P', '_S') if tank.get('mirror') else ('',):
            ident = tank['id']+suffix
            purpose = purposes.get(ident, tank['purpose'])
            volumes[ident] = volume*ratios.get(purpose, 1.)

    margins = []
    for case in loading.get('cases', []):
        supplies = loading['supply_states'][case['supply_state']] if 'supply_state' in case else []
        cargo = loading['cargo_plans'][case['cargo_plan']] if 'cargo_plan' in case else []
        for item in [*supplies, *cargo, *case.get('items', [])]:
            ident = item.get('geometry_id')
            if ident not in volumes:
                continue
            limit = float(item.get('maximum_fill_fraction', 1.))
            fill = (float(item['fill_fraction']) if 'fill_fraction' in item else
                    float(item['mass_t'])/(float(item['density_t_m3'])*volumes[ident]))
            if 'fill_fraction' not in item and fill > limit > 0:
                row['volume_factor'] = max(row.get('volume_factor', 1.), fill/limit)
            margins.append((limit-fill, case['case_id'], ident, fill, limit))
            if not 0 <= fill <= limit <= 1:
                row['issues'].append(f"{case['case_id']} 工况 {ident} 装载率 {fill:.2%}，上限 {limit:.2%}")
    if margins:
        margin, case, ident, fill, limit = min(margins)
        row.update(critical_case=case, critical_space=ident, fill=fill, fill_limit=limit,
                   fill_margin_pct=100*margin)


def assess(row, trial, base, settings):
    cfg = trial.config
    dims = row['dimensions']
    shape = deepcopy(cfg.get('compartments',{}))
    scale_layout({'design':cfg['design'],'compartments':shape}, dims)
    layout = compartment_layout(base.inputs,base.source,dims,trial.rings,shape)
    mesh = cfg['mesh']
    holds = make_compartments(base.inputs,trial.rings,mesh['bulkhead_thickness_mm']/1000,
                              mesh['partition_thickness_mm']/1000,layout=layout,cargo_only=True)
    capacity = sum(h['checks']['signed_volume_m3'] for h in holds)*shape.get('net_volume_ratios',{}).get('cargo',1.)
    row['capacity_m3'] = capacity
    if cfg.get('loading'):
        check_loads(row, cfg['loading'], shape, holds)
    if 'noncargo_t' in settings and 'stowage_m3_t' in settings:
        required = (cfg['design']['target_deadweight_t']-settings['noncargo_t'])*settings['stowage_m3_t']
        row['capacity_margin_m3'] = capacity-required
        if required <= 0 or capacity < required:
            row['issues'].append('散装舱容或非货载重不满足要求')
    fb = cfg.get('hydrostatics',{}).get('freeboard')
    if fb and row['summer_draft_m'] is not None:
        upper = {part['id']+'_top_edge':part['top_edge'] for part in
                 raised_parts(base.inputs,base.deck_edge,base.source,dims)}
        if not upper:
            row['issues'].append('缺少艏艉楼资料')
        else:
            result = freeboard_values(dims,row['summer_draft_m'],fb,trial.hydro(),trial.geometry(),upper)
            if result is None:
                row['issues'].append('超出干舷表范围')
            else:
                row['freeboard_margin_mm'] = result[0][0]['裕量']
                row['issues'].extend(c['项目']+'不足' for c in result[0] if c['裕量']<0)
    power = cfg.get('powering')
    if not power:
        return
    model = HoltropResistance(hull_inputs(trial,dims[T],0.,power['resistance']))
    row['resistance_kN'] = model.at_speed(power['target_speed_kn'])['total_resistance_kN']
    pair, _, _ = select_pair(power,model,speed_grid(power))
    if not pair:
        row['issues'].append('无适配机桨')
        return
    row['smcr_kW'] = pair[1]['smcr_kW']
    row['brake_kW'] = pair[2]['brake_power_kW']
    curve = power['engine'].get('sfoc_curve')
    if curve:
        loads, rates = np.asarray(curve, float).T
        load = row['brake_kW']/row['smcr_kW']
        if loads[0] <= load <= loads[-1]:
            row['fuel_t_day'] = float(np.interp(load, loads, rates))*row['brake_kW']*24/1e6
    cost = cfg.get('design_assessment',{}).get('cost')
    if cost:
        quantities = dict(steel_mass_t=(row['steel_t'],'t','钢料'),
                          engine_smcr_kW=(row['smcr_kW'],'kW','主机'),
                          hatch_count=(len(holds),'套','舱盖'),crane_count=(len(holds)-1,'台','吊机'))
        row['cost_10k'] = estimate_cost(cost,quantities,cfg['design']['target_deadweight_t'])['total_CNY']/10000

def solve(code, base, config, fixed, varied, physical, seed, history, start=None):
    source = base.source
    design = config['design']
    settings = design['sizing']
    ref = settings['reference']
    target = design['target_deadweight_t']
    condition = settings.get('condition','summer')
    active = T if condition=='design' else TS
    dims = start.copy() if start is not None else dimensions(source, fixed, varied, seed['scale'])
    if code=='A' and start is None:
        dims = {k:source[k]*seed['scale'] for k in (L,B,D,T,TS,LOA)}
    controls = [k for k in (L,B,active) if k in varied]
    row = dict(code=code, dimensions=dims, issues=[])
    trial = None
    # 先以母型方形系数作诺曼修正，再以同一网格积分求实际载重量。
    cb0 = ref['displacement_t']/(ref['density_t_m3']*source[L]*source[B]*source[TS])
    rho = config['environment']['water_density_t_m3']
    for step in range(20):
        if not 0 < dims[T] <= dims[TS] < dims[D] or dims[LOA] <= dims[L]:
            raise ValueError('吃水、型深或总长约束冲突')
        if step and condition=='summer' and settings.get('centimetre_design') and code!='M':
            # 先选厘米尺度，再用实际网格复算。结构吃水载重不足时至少增加一厘米。
            for key in (L,B,D,T,TS,LOA):
                if key not in fixed and not code.startswith('P'):
                    dims[key] = round(dims[key], 2)
        if step == 0:
            mass = weights(ref,source,dims,cb0)
            displacement = rho*dims[L]*dims[B]*dims[active]*cb0
            draft = dims[active]
        else:
            trial = trial_hull(base,dims,config,physical)
            ts = trial.hydro().evaluate(dims[TS])
            mass = weights(ref,source,dims,ts['CB'])
            if code=='M':
                mass['lightweight_t'] = lightweight_value(config)[0] or mass['lightweight_t']
                mass['steel_t'] = config.get('design_assessment',{}).get('cost',{}).get('steel_mass_t',mass['steel_t'])
            limit = ts if active==TS else trial.hydro().evaluate(dims[T])
            displacement, draft = limit['DISP'], dims[active]
            if condition=='summer':
                point,_,_ = trial.hydro().solve_upright_draft(target+mass['lightweight_t'],ts)
                if point:
                    displacement, draft = point['DISP'],point['draft_m']
        centers = {}
        if code != 'M' and settings.get('weight_groups'):
            light = aggregate(grouped_lightship(config, dims, mass))
            mass['lightweight_t'] = light['mass_t']
            centers = {k:light[k] for k in ('LCG_m','TCG_m','KG_m')}
        error = target+mass['lightweight_t']-displacement
        correction = seed['norman']*error
        history.append(dict(code=code,step=step,lbp_m=dims[L],beam_m=dims[B],draft_m=draft,
                            displacement_t=displacement,lightweight_t=mass['lightweight_t'],
                            residual_t=error,correction_t=correction, **centers))
        if step and (abs(error)<.00005 or not controls or code=='M'):
            break
        if not controls or code=='M' or (condition=='summer' and step==0 and error<=0):
            continue
        # 按诺曼修正同步调整自由尺度，确保厘米取值后仍有尺度发生变化。
        if step<19:
            factor = (1+correction/displacement)**(1/len(controls))
            if step and condition=='summer' and settings.get('centimetre_design') and error>0:
                factor = max(factor, 1+.01/max(dims[k] for k in controls))
            if code=='A':
                for k in dims:
                    dims[k] *= factor
                continue
            if L in controls and LOA not in fixed:
                dims[LOA] += dims[L]*(factor-1)
            for k in controls:
                dims[k] *= factor
    if condition!='summer':
        point,_,_ = trial.hydro().solve_upright_draft(target+mass['lightweight_t'],ts)
    if point is None:
        row['issues'].append('结构吃水载重不足')
    if abs(error)>.0001:
        row['issues'].append('指定条件载重量未闭合')
    row.update(**mass, **centers, cb=ts['CB'],lb_ratio=dims[L]/dims[B],bd_ratio=dims[B]/dims[D],
               bt_ratio=dims[B]/dims[T],ts_dwt_t=ts['DISP']-mass['lightweight_t'],
               displacement_t=displacement,dwt_t=displacement-mass['lightweight_t'],
               residual_t=error, summer_draft_m=summer_design_draft(point['draft_m'],design) if point else None,
               change=sum(abs(dims[k]/source[k]-1) for k in (L,B,D,T,TS)))
    if code=='M':
        row.update(outfit_t=None,machinery_t=None)
    assess(row,trial,base,settings)
    return row


def compare(ctx, mode, settings):
    config = ctx.config
    design = config['design']
    source = ctx.data[1]['dimensions']
    requested = design.get('target_dimensions', {})
    manual = resolve_dimensions(source, requested) if mode=='manual' else None
    if manual and manual[T] > manual[TS]:
        raise ValueError('设计吃水不能大于结构吃水。')
    if mode!='manual' and (groups := settings.get('weight_groups')):
        if not isinstance(groups,dict) or set(groups)!={'outfit','machinery'} or not all(
                isinstance(v,list) and v for v in groups.values()):
            raise ValueError('空船分组需要 outfit 和 machinery 两组分段编号。')
        if not (config.get('loading') or {}).get('lightweight_components') or not settings.get('layout_reference_m'):
            raise ValueError('空船分组需要全局空船分段和布置基准尺度。')
    ref = settings.get('reference')
    result = dict(mode=mode,condition=settings.get('condition','summer'),source=source,
                  reference=ref,history=[],rows=[],chosen=None,recommended=None)
    if not ref or not design.get('target_deadweight_t') or (mode == 'manual' and
            not all(ref.get(k) for k in ('displacement_t','steel_t','outfit_t','machinery_t','density_t_m3'))):
        if mode!='manual':
            raise ValueError('自动定尺度需要母型排水量及钢料、舾装、机电重量。')
        result['chosen'] = dict(code='M',dimensions=manual)
        return result
    seed = initial(ref,design['target_deadweight_t'])
    result['seed'] = seed
    result['target_t'] = design['target_deadweight_t']
    locked = settings.get('locked',[B,D,T,TS]) if mode=='semi' else []
    if set(locked)-{L,B,D,T,TS,LOA}:
        raise ValueError('半自动锁定项仅支持六项主尺度。')
    fixed = {k:requested.get(k, source[k]) for k in locked}
    if mode == 'semi':
        # 手动对照可沿用存档值，未锁定的输入不参与 E 案。
        try:
            manual = resolve_dimensions(source, requested)
        except ValueError:
            manual = None
    result['locked'] = locked
    base = prepare_hull(ctx,manual if mode=='manual' else source)
    plates = set(map(tuple,base.plate_faces))
    physical = np.array([tuple(f) in plates for f in base.hydro_faces])
    if mode == 'auto':
        from dimension_search import optimize
        scan = optimize(ctx, base, physical, result)
        write_csv(ctx.output(2)/'search.csv', scan)
        if (set(config['tasks'])-{'input','principal_design','report'}
                and ('criteria' in config['tasks'] or any(key in settings.get('search', {}) for key in
                     ('review_count','max_sf_t','max_bm_tm','min_draft_margin_mm')))):
            from candidate_review import review_candidates
            review_candidates(ctx, result)
        return result
    variants = [('A',{},[L,B,D,T,TS]),('B',{},[L,B]),('C',{},[L]),('D',{},[B]),
                ('E',fixed,[k for k in (L,B,D,T,TS) if k not in fixed]),('M',manual,[])]
    if manual is None:
        variants = variants[:-1]
    if mode == 'approx':
        method = settings.get('method', 'A')
        if method not in ('A','B','C','D'):
            raise ValueError('近似方法应为 A、B、C 或 D。')
        variants = [item for item in variants if item[0] == method]
        result['method'] = method
        # 保持母型方形系数，体积比按参与缩放的 L、B、Ts 三项分摊。
        keys = variants[0][2]
        power = sum(key in keys for key in (L, B, TS))
        factor = (seed['delta_t']*ref['density_t_m3']/
                  (ref['displacement_t']*config['environment']['water_density_t_m3']))**(1/power)
        result['estimate'] = dimensions(source, {}, keys, factor)
    elif mode == 'manual':
        variants = variants[-1:]
    for code, locks, varied in variants:
        print(f'[02.{code}] {NAMES[code]}',flush=True)
        try:
            row = solve(code,base,config,locks,varied,physical,seed,result['history'],
                        start=result.get('estimate'))
            if (mode == 'approx' and result['condition'] == 'summer'
                    and settings.get('layout_reference_m') and 'volume_factor' in row):
                # 沿原近似方法放大布置，按最紧张舱室的净容积需求向上取整至厘米。
                factor = row['volume_factor']**(1/power)
                revised = row['dimensions'].copy()
                for key in varied:
                    revised[key] = float(np.ceil(revised[key]*factor*100)/100)
                revised[LOA] = (round(source[LOA]*revised[L]/source[L], 2) if D in varied
                                else source[LOA]-source[L]+revised[L])
                result['volume_factor'] = row['volume_factor']
                row = solve(code,base,config,locks,varied,physical,seed,result['history'],start=revised)
        except ValueError as error:
            row = dict(code=code,dimensions={},issues=[str(error)])
        result['rows'].append(row)
    feasible = [r for r in result['rows'] if r['code'] in ('A','B','C','D') and not r['issues']]
    if feasible:
        result['recommended'] = min(feasible,key=lambda r:(round(r['change'],3),r.get('cost_10k',0),
                                      r.get('resistance_kN',0),-r.get('capacity_m3',0)))['code']
    selected = {'semi':'E','manual':'M','approx':result.get('method')}[mode]
    chosen = next((r for r in result['rows'] if r['code']==selected),None)
    if mode=='manual':
        result['chosen'] = dict(code='M',dimensions=manual)
    elif chosen and not chosen['issues']:
        result['chosen'] = chosen
    return result


def comparison_rows(result):
    out = []
    for r in result['rows']:
        d = r['dimensions']
        out.append({'方案':r['code']+' '+scheme_name(r['code']), '初筛':'、'.join(r['issues']) or '通过已算项',
            '总长 m':d.get(LOA),'垂线间长 m':d.get(L),'型宽 m':d.get(B),'型深 m':d.get(D),
            '设计吃水 m':d.get(T),'结构吃水 m':d.get(TS),'夏季吃水 m':r.get('summer_draft_m'),
            'L/B':r.get('lb_ratio'),'B/D':r.get('bd_ratio'),'B/T':r.get('bt_ratio'),'Cb(Ts)':r.get('cb'),
            '排水量 t':r.get('displacement_t'),'钢料 t':r.get('steel_t'),'舾装 t':r.get('outfit_t'),
            '机电 t':r.get('machinery_t'),'空船 t':r.get('lightweight_t'),'载重量 t':r.get('dwt_t'),
            '结构吃水载重 t':r.get('ts_dwt_t'),'净舱容 m³':r.get('capacity_m3'),'舱容余量 m³':r.get('capacity_margin_m3'),
            '干舷余量 mm':r.get('freeboard_margin_mm'),'设计阻力 kN':r.get('resistance_kN'),
            '主机功率 kW':r.get('smcr_kW'),'造价 万元':r.get('cost_10k'),'尺度相对变化合计':r.get('change'),
            '制动功率 kW':r.get('brake_kW'),'主机日油耗 t/d':r.get('fuel_t_day'),'寻优阶段':r.get('stage'),
            'Pareto 前沿':('是' if r.get('pareto') else '否') if 'pareto' in r else None,
            '归一化距离':r.get('distance'),'控制工况':r.get('critical_case'),'控制舱室':r.get('critical_space'),
            '装载率':r.get('fill'),'装载率上限':r.get('fill_limit'),'装载率余量 / 百分点':r.get('fill_margin_pct')})
    return out


def screening_table(rows, schemes, label='初筛'):
    """表内保留结论，逐项说明使用表格外的整行宽度。"""
    details = []
    for row, scheme in zip(rows, schemes, strict=True):
        issues = scheme['issues']
        row[label] = f'未通过（{len(issues)} 项）' if issues else '通过已算项'
        if issues:
            items = ''.join(f'<li>{escape(issue)}</li>' for issue in issues)
            details.append(f'<details class="screen-reasons"><summary>{escape(scheme["code"])} · '
                           f'未通过原因（{len(issues)} 项）</summary><ol>{items}</ol></details>')
    return '<div class="screening">'+table(rows)+''.join(details)+'</div>'


def summary(result):
    chosen = result['chosen']
    label = '未选定' if not chosen else chosen['code']+' '+scheme_name(chosen['code'])
    body = f"<p>{MODES[result['mode']]}模式，采用方案 {label}。载重量条件为{CONDITIONS[result['condition']]}。</p>"
    if 'search' in result:
        from dimension_search import search_summary
        body += search_summary(result)
    if not result['rows']:
        return body+table([chosen['dimensions']]) if chosen else body
    seed, ref = result['seed'],result['reference']
    if result['mode']=='semi':
        names = dict(zip((L,B,D,T,TS,LOA),('垂线间长','型宽','型深','设计吃水','结构吃水','总长')))
        body += '<p>锁定项目为' + ('、'.join(names[k] for k in result['locked']) or '无') + '。</p>'
    if result['mode']=='approx':
        body += table([{'参数':label, '母型 / m':result['source'][k], '近似值 / m':result['estimate'][k],
                        '复核后 / m':result['rows'][0]['dimensions'].get(k)}
                       for k,label in zip((L,B,D,T,TS,LOA),('垂线间长','型宽','型深','设计吃水','结构吃水','总长'))])
        body += (f"<p>采用{NAMES[result['method']]}法。按母型载重量系数估算排水量，结合两船水密度换算排水体积比。"
                 "相似缩放取体积比的立方根，长宽同步调整取平方根，单独调整船长或型宽时直接采用体积比。"
                 "网格复核后按载重量差进行诺曼修正。</p>")
        if 'volume_factor' in result:
            body += f"<p>按逐舱装载率校核，所需净容积至少增加 {result['volume_factor']-1:.3%}。沿原方法调整尺度后再次复核。</p>"
    if result['mode']=='semi':
        body += f"<p>A～D 对照方案优选 {result['recommended'] or '无可行方案'}，E 按锁定条件计算，M 为手动对照。</p>"
    if any('LCG_m' in row for row in result['rows']):
        body += '<h3>分组空船重心估算</h3><p>按钢料、舾装和机电分组换算重量及一阶矩。整船复核时，分段重心随实际舱界更新。</p>'
        body += table([{'方案':row['code'], '重量 / t':row['lightweight_t'], 'LCG / m':row['LCG_m'],
                        'TCG / m':row['TCG_m'], 'KG / m':row['KG_m']} for row in result['rows'] if 'LCG_m' in row])
    rows = comparison_rows(result)
    keys = list(rows[0])
    tables = ''
    for title, columns in [('主尺度与初筛',keys[:9]),('尺度比与重量',keys[:1]+keys[9:20]),
                            ('舱容、干舷与经济性',keys[:1]+keys[20:-5]),
                            ('逐舱装载率最小余量',keys[:1]+keys[-5:])]:
        part = [{k:r[k] for k in columns} for r in rows]
        tables += '<h3>'+title+'</h3>'
        tables += screening_table(part, result['rows']) if '初筛' in columns else table(part)
    body += (f"<h3>母型与初估</h3><p>目标 {result['target_t']:,.2f} t。母型排水量 {ref['displacement_t']:,.2f} t，"
             f"钢料、舾装、机电分别为 {ref['steel_t']}、{ref['outfit_t']}、{ref['machinery_t']} t。"
             f"载重量系数 {seed['eta']:.7f}，初估排水量 {seed['delta_t']:,.3f} t，立方根尺度比 {seed['scale']:.7f}，"
             f"诺曼系数 {seed['norman']:.5f}。</p>"
             "<h3>估算公式</h3><p>下标 0 表示母型。Δ 为排水量，W<sub>H</sub>、W<sub>O</sub>、W<sub>M</sub> 分别为钢料、舾装和机电重量，单位为 t。</p>"
             '<div class="formula">η = 1 − (W<sub>H0</sub> + W<sub>O0</sub> + W<sub>M0</sub>) / Δ<sub>0</sub></div>'
             '<div class="formula">Δ<sub>初估</sub> = DWT<sub>目标</sub> / η</div>'
             '<div class="formula">λ = (Δ<sub>初估</sub> / Δ<sub>0</sub>)<sup>1/3</sup></div>'
             '<div class="formula">N = 1 / [1 − (W<sub>H0</sub> + ⅔ × (W<sub>O0</sub> + W<sub>M0</sub>)) / Δ<sub>0</sub>]</div>'
             '<p>λ 为初估尺度比，N 为诺曼系数。钢料按垂线间长、型宽、型深、结构吃水和方形系数的相对变化修正。舾装按长宽乘积的比例换算，机电沿用母型估值。</p>'
             '<div class="formula">C<sub>B</sub> = ∇<sub>s</sub> / (L<sub>BP</sub> × B × T<sub>s</sub>)</div>'
             '<div class="formula">W<sub>H</sub> = W<sub>H0</sub> × (L / L<sub>0</sub>)<sup>1.878</sup> × (B / B<sub>0</sub>)<sup>0.695</sup> × (D / D<sub>0</sub>)<sup>−0.189</sup> × (T<sub>s</sub> / T<sub>s0</sub>)<sup>0.158</sup> × (C<sub>B</sub> / C<sub>B0</sub>)<sup>0.197</sup></div>'
             '<p>式中 L 取垂线间长，∇<sub>s</sub> 为结构吃水下的型排水体积，单位为 m³。</p>'+tables+
             "<p>初筛结果仅包含已配置的校核项。整船复核结果单独列示。</p>"
             "<p class='note'>EEDI 仅用于计算和比较，不参与设计校核、方案筛选或寻优排序。</p>"
             "<h3>迭代记录</h3><p>第 0 次采用母型 Cb 估算。偏差为目标减实算载重量，建议排水量修正等于偏差乘诺曼系数。"
             "夏季条件优先反算吃水，结构吃水不足时再调整尺度。手动方案只核算。</p>"+
             table([{'方案':i['code'],'步':i['step'],'LBP m':i['lbp_m'],'B m':i['beam_m'],'吃水 m':i['draft_m'],
                     '排水量 t':i['displacement_t'],'空船 t':i['lightweight_t'],'偏差 t':i['residual_t'],
                     '建议修正 t':i['correction_t'],
                     **{k:i[k] for k in ('LCG_m','TCG_m','KG_m') if k in i}} for i in result['history']]))
    return body


def run(ctx):
    settings = ctx.config['design'].get('sizing',{})
    result = compare(ctx,settings.get('mode','manual'),settings)
    out = ctx.output(2)
    if 'reviews' not in result:
        (out/'review.csv').unlink(missing_ok=True)
    if 'search' not in result:
        (out/'search.csv').unlink(missing_ok=True)
    for filename, rows in [('comparison.csv', comparison_rows(result)), ('iterations.csv', result['history'])]:
        if rows:
            write_csv(out/filename, rows)
        else:
            (out/filename).unlink(missing_ok=True)
    name = ctx.config.get('name',ctx.case_dir.name)
    links = [(file, label) for file, label in [('comparison.csv','方案对比'),('iterations.csv','迭代记录'),
                                               ('search.csv','全部扫描点'), ('review.csv','整船复核')] if (out/file).is_file()]
    page = document(name,'主尺度确定与方案比较',{2:summary(result)},(result['chosen'] or {}).get('dimensions',{}),links)
    (out/'principal_design.html').write_text(page,encoding='utf8')
    save_json(out/'principal_design.json',result)
    return result

