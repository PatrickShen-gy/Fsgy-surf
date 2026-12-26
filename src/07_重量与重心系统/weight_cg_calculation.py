"""User loading weights, moments and free-surface correction."""
import math
from fsgy_surf.config.design import requested_lightweight
from fsgy_surf.io.files import save_json, write_csv

def aggregate(items):
    if any(not math.isfinite(float(r[k])) for r in items for k in ['mass_t','LCG_m','TCG_m','KG_m','FSM_tm']):
        raise ValueError('载荷有缺失或非有限重量/坐标/FSM')
    if any(r['mass_t']<0 or r['FSM_tm']<0 for r in items):raise ValueError('重量及FSM不能为负')
    mass=math.fsum(r['mass_t'] for r in items)
    moment={key:math.fsum(r['mass_t']*r[key] for r in items) for key in ['LCG_m','TCG_m','KG_m']}
    fsm=math.fsum(r['FSM_tm'] for r in items)
    result=dict(mass_t=mass,**{k:moment[k]/mass if mass>0 else 0. for k in moment},FSM_tm=fsm,
                longitudinal_moment_tm=moment['LCG_m'],transverse_moment_tm=moment['TCG_m'],vertical_moment_tm=moment['KG_m'],
                item_count=len(items),positive_mass_items=sum(r['mass_t']>0 for r in items))
    result['KG_correction_m']=fsm/mass if mass>0 else 0.
    result['KG_effective_m']=result['KG_m']+result['KG_correction_m']
    return result


def grouped_lightship(config, dims, masses):
    """由用户指定机电和舾装分段，其余为钢料。组内分布保持母型质量比例。"""
    sizing = config['design']['sizing']
    mapping = sizing['weight_groups']
    source = config['loading']['lightweight_components']
    ids = {item['id'] for item in source}
    assigned = {}
    for group in ('outfit', 'machinery'):
        for ident in mapping[group]:
            if ident not in ids or ident in assigned:
                raise ValueError(f'空船重量分组编号重复或不存在：{ident}')
            assigned[ident] = group
    base = sizing['layout_reference_m']
    sx, sy, sz = [dims[k]/v for k,v in zip(('lbp_m','beam_m','depth_m'),base)]
    items = []
    for group in ('steel','outfit','machinery'):
        parts = [item for item in source if assigned.get(item['id'], 'steel') == group]
        total = math.fsum(item['mass_t'] for item in parts)
        if total <= 0:
            raise ValueError(f'空船重量分组 {group} 需要正的基准质量。')
        for item in parts:
            part = dict(item, weight_group=group, mass_t=item['mass_t']*masses[group+'_t']/total,
                        LCG_m=item['LCG_m']*sx, TCG_m=item.get('TCG_m',0.)*sy,
                        KG_m=item['KG_m']*sz, FSM_tm=0.)
            if 'span_m' in item:
                part['span_m'] = [x*sx for x in item['span_m']]
            items.append(part)
    return items


def calculate_case(items,lightweight):
    deadweight=aggregate(items)
    total=aggregate([lightweight]+items)
    if total['mass_t']<=0:raise ValueError('总重量必须大于0')
    groups=[dict(category=cat,**aggregate([r for r in items if r['category']==cat]))
            for cat in dict.fromkeys(r['category'] for r in items)]
    return dict(total=total,deadweight=deadweight,groups=groups,lightweight=lightweight)


def load_item(ctx, spec):
    row = dict(spec)
    # 空船分段按新舱界更新范围，保留原分段重心的相对位置。
    if 'span_space' in row:
        space = next(s for s in ctx.data[3]['compartments'] if s['id']==row['span_space'])
        a,b = row['span_m']
        ratio = (row['LCG_m']-a)/(b-a)
        row['span_m'] = [space['start_m'],space['end_m']]
        row['LCG_m'] = space['start_m']+ratio*(space['end_m']-space['start_m'])
    if 'bulkhead_index' in row:
        row['LCG_m'] = ctx.data[3]['layout']['bulkhead_centers_x_m'][row['bulkhead_index']]
    row.setdefault('category', 'Mass Load')
    if 'hold_id' in row and row['hold_id'] not in {
            space['id'] for space in ctx.data[3]['compartments'] if space['category'] == 'cargo'}:
        raise ValueError(f'Unknown cargo hold_id: {row["hold_id"]}')
    if 'geometry_id' in row:
        space = next((p for p in ctx.data[3]['compartments'] if p['id'] == row['geometry_id']), None)
        if space is None:
            raise ValueError(f'Unknown geometry_id: {row["geometry_id"]}')
        density = float(row['density_t_m3'])
        if not math.isfinite(density) or density <= 0:
            raise ValueError('density_t_m3 must be positive')
        ratio = space.get('net_volume_ratio', 1.)
        net_volume = space.get('net_volume_m3', space['volume_m3'])
        if 'mass_t' in row and 'fill_fraction' not in row:
            fill = float(row['mass_t'])/(density*net_volume)
        else:
            fill = float(row['fill_fraction'])
        limit = float(row.get('maximum_fill_fraction', 1.))
        if not 0 <= fill <= limit <= 1:
            raise ValueError(f'{row["id"]} 装载率 {fill:.4f} 超出舱室装载上限 {limit:.4f}')
        attributes = ctx.fill(row['geometry_id'], fill)
        if type(row.get('free_surface', True)) is not bool:
            raise ValueError('free_surface must be true or false')
        row.update(mass_t=attributes['volume_m3']*density*ratio, fill_fraction=fill,
                   loaded_volume_m3=attributes['volume_m3']*ratio, net_capacity_m3=net_volume,
                   LCG_m=attributes['CGX_m'] if attributes['CGX_m'] is not None else 0.,
                   TCG_m=attributes['CGY_m'] if attributes['CGY_m'] is not None else 0.,
                   KG_m=attributes['CGZ_m'] if attributes['CGZ_m'] is not None else 0.,
                   FSM_tm=attributes['free_surface_IT_m4']*density if row.get('free_surface', True) else 0.)
        row.setdefault('span_m', [space['start_m'], space['end_m']])
    else:
        for key in ('mass_t', 'LCG_m', 'KG_m'):
            row[key] = float(row[key])
        row.setdefault('TCG_m', 0.)
        row.setdefault('FSM_tm', 0.)
    row['TCG_m'] = float(row['TCG_m'])
    row['FSM_tm'] = float(row['FSM_tm'])
    if 'span_m' in row:
        if len(row['span_m']) != 2:
            raise ValueError('span_m requires [aft_x_m, fore_x_m]')
        a, b = map(float, row['span_m'])
        if not (math.isfinite(a) and math.isfinite(b) and a < b):
            raise ValueError('span_m requires finite aft_x_m < fore_x_m')
        row['span_m'] = [a, b]
    return row


def ballast_items(ctx, states, existing_items):
    """Expand region ID -> fill fraction; all geometric properties come from stage 03/06."""
    if not isinstance(states, dict):
        raise ValueError('ballast must map spatial block IDs to fill fractions')
    blocks = {block['id']: block for block in ctx.data[3]['compartments']}
    existing = {item['geometry_id'] for item in existing_items if 'geometry_id' in item}
    density = ctx.config['environment']['water_density_t_m3']
    result = []
    for ident, fill in states.items():
        if ident not in blocks or blocks[ident]['purpose'] != 'ballast_water':
            raise ValueError(f'{ident}: 请从几何重建结果 spatial_blocks.json 中选择压载水舱。')
        if ident in existing:
            raise ValueError(f'{ident}: specify ballast state either in ballast or items, not both')
        if isinstance(fill, bool):
            fill = int(fill)
        if not isinstance(fill, (int, float)) or not math.isfinite(fill) or not 0 <= fill <= 1:
            raise ValueError(f'{ident}: ballast fill fraction must be between 0 and 1')
        result.append(load_item(ctx, dict(id='BALLAST_'+ident, category='Ballast Water',
            geometry_id=ident, fill_fraction=float(fill), density_t_m3=density, free_surface=True)))
    return result


def run(ctx):
    loading = ctx.config['loading']
    global_mass = requested_lightweight(ctx.config)
    cases, totals, item_rows = [], [], []
    for case in loading['cases']:
        cid = case['case_id']
        raw_light = case.get('lightweight', loading.get('lightweight'))
        components = case.get('lightweight_components', loading.get('lightweight_components'))
        if 'lightweight' in case and 'lightweight_components' not in case:
            components = None
        override = None if 'lightweight' in case or 'lightweight_components' in case else global_mass
        if components:
            light_items = [load_item(ctx, dict(item, category='Lightweight')) for item in components]
            properties = aggregate(light_items)
            if override is not None:
                if properties['mass_t'] <= 0:
                    raise ValueError('Lightweight components need positive total mass to apply LW0')
                factor = override / properties['mass_t']
                for item in light_items:
                    item['mass_t'] *= factor
                properties = aggregate(light_items)
            light = dict(id='LIGHTSHIP', category='Lightweight', **properties)
        elif raw_light:
            if override is not None:
                raw_light = dict(raw_light, mass_t=override)
            light = load_item(ctx, dict(raw_light, category='Lightweight'))
            if override is not None:
                light['mass_t'] = override
            light.setdefault('id', 'LIGHTSHIP')
            light_items = [light]
        else:
            raise ValueError(f'{cid}: provide lightweight or lightweight_components')
        supplies = loading['supply_states'][case['supply_state']] if 'supply_state' in case else []
        cargo = loading['cargo_plans'][case['cargo_plan']] if 'cargo_plan' in case else []
        items = [load_item(ctx, item) for item in [*supplies, *cargo, *case.get('items', [])]]
        states = dict(loading.get('ballast', {}))
        states.update(case.get('ballast', {}))
        items.extend(ballast_items(ctx, states, items))
        if len({row['id'] for row in items}) != len(items):
            raise ValueError(f'{cid}: item IDs must be unique')
        calculated = calculate_case(items, light)
        entry = dict(case_id=cid, description=case.get('description', cid),
                     items=items, lightweight_components=light_items,
                     calculated=calculated)
        cases.append(entry)
        totals.append(dict(case_id=cid, deadweight_t=calculated['deadweight']['mass_t'],
                           cargo_t=math.fsum(r['mass_t'] for r in items if r.get('hold_id')),
                           **calculated['total']))
        item_rows.extend(dict(case_id=cid, **item) for item in light_items + items)
    out = ctx.output(7)
    groups = []
    for case in cases:
        items = case['lightweight_components']
        for key in dict.fromkeys(item.get('weight_group','原始分段') for item in items):
            parts = [i for i in items if i.get('weight_group','原始分段')==key]
            groups.append(dict(case_id=case['case_id'], group=key, **aggregate(parts)))
    write_csv(out/'lightship_groups.csv', groups)
    result = dict(cases=cases, lightship_groups=groups)
    save_json(out/'weights.json', result)
    write_csv(out/'weights.csv', totals)
    write_csv(out/'items.csv', item_rows)
    cargo_rows = [dict(case_id=r['case_id'], hold_id=r['hold_id'], cargo_mass_t=r['mass_t'],
                       stowage_factor_m3_t=1/r['density_t_m3'],
                       required_volume_m3=r['loaded_volume_m3'], net_capacity_m3=r['net_capacity_m3'],
                       volume_margin_m3=r['net_capacity_m3']-r['loaded_volume_m3'])
                  for r in item_rows if 'hold_id' in r and 'net_capacity_m3' in r]
    if cargo_rows:
        write_csv(out/'cargo_capacity.csv', cargo_rows)
    else:
        (out/'cargo_capacity.csv').unlink(missing_ok=True)
    return result
