"""02 载重量系数初估、诺曼修正和三维船型方案比选。"""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from fsgy_surf.config.design import resolve_dimensions, lightweight_value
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

L, B, D, T, TS, LOA = 'lbp_m', 'beam_m', 'depth_m', 'design_draft_m', 'scantling_draft_m', 'loa_m'
NAMES = {'A':'相似缩放','B':'调整船长和型宽','C':'仅调整船长','D':'仅调整型宽','E':'自定义约束','M':'手动输入'}
MODES = {'manual':'手动','semi':'半自动','auto':'自动'}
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
    scale_layout(config, row['dimensions'])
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
    cost = cfg.get('design_assessment',{}).get('cost')
    if cost:
        quantities = dict(steel_mass_t=(row['steel_t'],'t','钢料'),
                          engine_smcr_kW=(row['smcr_kW'],'kW','主机'),
                          hatch_count=(len(holds),'套','舱盖'),crane_count=(len(holds)-1,'台','吊机'))
        row['cost_10k'] = estimate_cost(cost,quantities,cfg['design']['target_deadweight_t'])['total_CNY']/10000

def solve(code, base, config, fixed, varied, physical, seed, history):
    source = base.source
    design = config['design']
    settings = design['sizing']
    ref = settings['reference']
    target = design['target_deadweight_t']
    condition = settings.get('condition','summer')
    active = T if condition=='design' else TS
    dims = dimensions(source, fixed, varied, seed['scale'])
    if code=='A':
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
        error = target+mass['lightweight_t']-displacement
        correction = seed['norman']*error
        history.append(dict(code=code,step=step,lbp_m=dims[L],beam_m=dims[B],draft_m=draft,
                            displacement_t=displacement,lightweight_t=mass['lightweight_t'],
                            residual_t=error,correction_t=correction))
        if step and (abs(error)<.00005 or not controls or code=='M'):
            break
        if not controls or code=='M' or (condition=='summer' and step==0 and error<=0):
            continue
        # 初算保留厘米精度，几何迭代不再取整。保持艏艉悬伸总长。
        if step<19:
            factor = (1+correction/displacement)**(1/len(controls))
            if code=='A':
                for k in dims:
                    dims[k] *= factor
                continue
            if L in controls and LOA not in fixed:
                dims[LOA] += dims[L]*(factor-1)
            for k in controls:
                dims[k] *= factor
    point,_,_ = trial.hydro().solve_upright_draft(target+mass['lightweight_t'],ts)
    if point is None:
        row['issues'].append('结构吃水载重不足')
    if abs(error)>.0001:
        row['issues'].append('指定条件载重量未闭合')
    row.update(**mass,cb=ts['CB'],lb_ratio=dims[L]/dims[B],bd_ratio=dims[B]/dims[D],
               bt_ratio=dims[B]/dims[T],ts_dwt_t=ts['DISP']-mass['lightweight_t'],
               displacement_t=displacement,dwt_t=displacement-mass['lightweight_t'],
               residual_t=error, summer_draft_m=point['draft_m'] if point else None,
               change=sum(abs(dims[k]/source[k]-1) for k in (L,B,D,T,TS)))
    if code=='M':
        row.update(outfit_t=None,machinery_t=None)
    assess(row,trial,base,settings)
    return row


def compare(ctx, mode, settings):
    config = ctx.config
    design = config['design']
    source = ctx.data[1]['dimensions']
    manual = resolve_dimensions(source,design['target_dimensions'])
    ref = settings.get('reference')
    result = dict(mode=mode,condition=settings.get('condition','summer'),source=source,
                  reference=ref,history=[],rows=[],chosen=None,recommended=None)
    if not ref or not design.get('target_deadweight_t'):
        if mode!='manual':
            raise ValueError('自动定尺度需要母型排水量及钢料、舾装、机电重量。')
        result['chosen'] = dict(code='M',dimensions=manual)
        return result
    seed = initial(ref,design['target_deadweight_t'])
    result['seed'] = seed
    result['target_t'] = design['target_deadweight_t']
    locked = settings.get('locked',[B,D,T,TS])
    if set(locked)-{L,B,D,T,TS,LOA}:
        raise ValueError('半自动锁定项仅支持六项主尺度。')
    fixed = {k:manual[k] for k in locked}
    result['locked'] = locked
    base = prepare_hull(ctx,source)
    plates = set(map(tuple,base.plate_faces))
    physical = np.array([tuple(f) in plates for f in base.hydro_faces])
    variants = [('A',{},[L,B,D,T,TS]),('B',{},[L,B]),('C',{},[L]),('D',{},[B]),
                ('E',fixed,[k for k in (L,B,D,T,TS) if k not in fixed]),('M',manual,[])]
    for code, locks, varied in variants:
        print(f'[02.{code}] {NAMES[code]}',flush=True)
        try:
            row = solve(code,base,config,locks,varied,physical,seed,result['history'])
        except ValueError as error:
            row = dict(code=code,dimensions={},issues=[str(error)])
        result['rows'].append(row)
    feasible = [r for r in result['rows'][:4] if not r['issues']]
    if feasible:
        result['recommended'] = min(feasible,key=lambda r:(round(r['change'],3),r.get('cost_10k',0),
                                      r.get('resistance_kN',0),-r.get('capacity_m3',0)))['code']
    selected = {'semi':'E','manual':'M','auto':result['recommended']}[mode]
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
        out.append({'方案':r['code']+' '+NAMES[r['code']], '初筛':'、'.join(r['issues']) or '通过已算项',
            '总长 m':d.get(LOA),'垂线间长 m':d.get(L),'型宽 m':d.get(B),'型深 m':d.get(D),
            '设计吃水 m':d.get(T),'结构吃水 m':d.get(TS),'夏季吃水 m':r.get('summer_draft_m'),
            'L/B':r.get('lb_ratio'),'B/D':r.get('bd_ratio'),'B/T':r.get('bt_ratio'),'Cb(Ts)':r.get('cb'),
            '排水量 t':r.get('displacement_t'),'钢料 t':r.get('steel_t'),'舾装 t':r.get('outfit_t'),
            '机电 t':r.get('machinery_t'),'空船 t':r.get('lightweight_t'),'载重量 t':r.get('dwt_t'),
            '结构吃水载重 t':r.get('ts_dwt_t'),'净舱容 m³':r.get('capacity_m3'),'舱容余量 m³':r.get('capacity_margin_m3'),
            '干舷余量 mm':r.get('freeboard_margin_mm'),'设计阻力 kN':r.get('resistance_kN'),
            '主机功率 kW':r.get('smcr_kW'),'造价 万元':r.get('cost_10k'),'尺度相对变化合计':r.get('change')})
    return out


def summary(result):
    chosen = result['chosen']
    label = '未选定' if not chosen else chosen['code']+' '+NAMES[chosen['code']]
    body = f"<p>{MODES[result['mode']]}模式，采用方案 {label}。载重量条件为{CONDITIONS[result['condition']]}。</p>"
    if not result['rows']:
        return body+table([chosen['dimensions']])
    seed, ref = result['seed'],result['reference']
    if result['mode']=='semi':
        names = dict(zip((L,B,D,T,TS,LOA),('垂线间长','型宽','型深','设计吃水','结构吃水','总长')))
        body += '<p>锁定项目为' + ('、'.join(names[k] for k in result['locked']) or '无') + '。</p>'
    rows = comparison_rows(result)
    keys = list(rows[0])
    tables = ''
    for title, columns in [('主尺度与初筛',keys[:9]),('尺度比与重量',keys[:1]+keys[9:20]),
                            ('舱容、干舷与经济性',keys[:1]+keys[20:])]:
        tables += '<h3>'+title+'</h3>'+table([{k:r[k] for k in columns} for r in rows])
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
             f"<p>自动推荐 {result['recommended'] or '无可行方案'}。A～D 先筛查载重、舱容、干舷和机桨，再依次比较五项尺度相对变化绝对值之和（按 0.1 个百分点取整）、造价、阻力和舱容。"
             "E 按锁定条件计算，M 保留手动输入，不拆分舾装和机电重量。未配置的校核留空。装载浮态与稳性另按采用方案计算。</p>"
             "<h3>迭代记录</h3><p>第 0 次采用母型 Cb 估算。偏差为目标减实算载重量，建议排水量修正等于偏差乘诺曼系数。"
             "夏季条件优先反算吃水，结构吃水不足时再调整尺度。手动方案只核算。</p>"+
             table([{'方案':i['code'],'步':i['step'],'LBP m':i['lbp_m'],'B m':i['beam_m'],'吃水 m':i['draft_m'],
                     '排水量 t':i['displacement_t'],'空船 t':i['lightweight_t'],'偏差 t':i['residual_t'],
                     '建议修正 t':i['correction_t']} for i in result['history']]))
    return body


def run(ctx):
    settings = ctx.config['design'].get('sizing',{})
    result = compare(ctx,settings.get('mode','manual'),settings)
    out = ctx.output(2)
    if result['rows']:
        write_csv(out/'comparison.csv',comparison_rows(result))
        write_csv(out/'iterations.csv',result['history'])
    name = ctx.config.get('name',ctx.case_dir.name)
    page = document(name,'主尺度确定与方案比较',{2:summary(result)},(result['chosen'] or {}).get('dimensions',{}))
    (out/'principal_design.html').write_text(page,encoding='utf8')
    save_json(out/'principal_design.json',result)
    return result

