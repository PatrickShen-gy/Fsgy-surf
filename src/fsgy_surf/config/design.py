"""Resolve target dimensions and compare design inputs with mesh calculations."""
import math

import numpy as np


DIMENSIONS = [
    ('loa_m', '总长 LOA', 'm'),
    ('lbp_m', '垂线间长 LBP', 'm'),
    ('beam_m', '型宽 B', 'm'),
    ('depth_m', '型深 D', 'm'),
    ('design_draft_m', '设计吃水 T', 'm'),
    ('scantling_draft_m', '结构吃水 Ts', 'm'),
]
PARAMETERS = [
    ('displacement_t', 'Ts排水量', 't'),
    ('lightweight_t', '空船重量 LW0', 't'),
    ('deadweight_t', 'Ts载重量 DW', 't'),
    ('block_coefficient', 'Ts方形系数 Cb', '—'),
]


def resolve_dimensions(source, requested):
    target = dict(requested)
    for key in ('lbp_m', 'beam_m', 'depth_m'):
        target[key] = float(requested.get(key, source[key]))
    length_scale = target['lbp_m'] / source['lbp_m']
    depth_scale = target['depth_m'] / source['depth_m']
    target['loa_m'] = float(requested.get('loa_m', source['loa_m'] * length_scale))
    target['design_draft_m'] = float(requested.get('design_draft_m', source['design_draft_m'] * depth_scale))
    source_scantling = source.get('scantling_draft_m', source['design_draft_m'])
    target['scantling_draft_m'] = float(requested.get('scantling_draft_m', source_scantling * depth_scale))
    if source['loa_m'] <= source['lbp_m']:
        raise ValueError('The mother-hull mapping requires mother_ship.dimensions.loa_m > lbp_m')
    if target['loa_m'] <= target['lbp_m']:
        raise ValueError('The mother-hull mapping requires target loa_m > lbp_m')
    if max(target['design_draft_m'], target['scantling_draft_m']) > target['depth_m']:
        raise ValueError('Design and scantling drafts must not exceed depth_m')
    return target


def longitudinal_scales(source, target):
    between_perpendiculars = target['lbp_m'] / source['lbp_m']
    overhang = (target['loa_m'] - target['lbp_m']) / (source['loa_m'] - source['lbp_m'])
    return between_perpendiculars, overhang


def shape_source(source, mesh):
    keys = ('middle_delta_m', 'fore_shift_m', 'aft_shift_m')
    shape = {key: float(mesh.get(key, 0.)) for key in keys}
    if mesh.get('sac_shift_m'):
        shape['sac_shift_m'] = mesh['sac_shift_m']
    if mesh.get('preserve_ends'):
        shape['preserve_ends'] = True
    return dict(source, shape=shape) if any(shape.values()) or 'target_cb' in mesh or 'target_cp' in mesh else source


def longitudinal_x(x, source, target):
    """Scale station coordinates between AP=0 and FP=LBP, and scale the overhangs separately."""
    x = np.asarray(x, dtype=float)
    between_perpendiculars, overhang = longitudinal_scales(source, target)
    if 'shape' in source:
        # 配套母型的 9～13 站为平行中体。两端按原长度比分担补偿量。
        shape = source['shape']
        length = target['lbp_m']
        delta = shape['middle_delta_m']
        if shape.get('preserve_ends'):
            delta += .8*(length-source['lbp_m'])
        fore_shift, aft_shift = shape['fore_shift_m'], shape['aft_shift_m']
        end_scale = length-delta/.8
        # 16t²(1-t)² 的最大绝对导数为 16/(3√3)，防止站序反转。
        slope = 16/(3*math.sqrt(3))
        if (.2*length+delta <= 0 or .45*end_scale <= slope*abs(aft_shift)
                or .35*end_scale <= slope*abs(fore_shift)):
            raise ValueError('中段长度或艏艉移站量过大，纵向映射不再单调。')
        s = np.clip(x/source['lbp_m'], 0., 1.)
        t = np.clip(np.minimum(s/.45, (1-s)/.35), 0., 1.)
        middle = np.clip((s-.45)/.20, 0., 1.)
        offset = delta*(middle-s)/.8
        shift = np.where(s < .5, -aft_shift, fore_shift)*16*t*t*(1-t)**2
        if offsets := shape.get('sac_shift_m'):
            # 移动面积曲线的纵向控制站。段端斜率为零，保持 AP、FP 和平行中体边界。
            stations = np.array([0., 3., 6., 9., 13., 15., 18., 20.])/20
            values = np.array([0., *offsets[:2], 0., 0., *offsets[2:], 0.])
            segment = np.searchsorted(stations[1:-1], s)
            ds = np.diff(stations)
            lower = end_scale-slope*np.where(stations[:-1]<.45, abs(aft_shift)/.45, abs(fore_shift)/.35)
            if np.any(lower+1.5*np.minimum(np.diff(values)/ds,0.) <= 0):
                raise ValueError('SAC 控制站移量过大，无法保持站序。')
            u = (s-stations[segment])/ds[segment]
            shift += values[segment]+np.diff(values)[segment]*u**2*(3-2*u)
        return s*length + offset + shift + (x-s*source['lbp_m'])*overhang
    if math.isclose(between_perpendiculars, overhang, rel_tol=1e-12):
        return x * between_perpendiculars
    fore = target['lbp_m'] + (x - source['lbp_m']) * overhang
    return np.where(x < 0, x * overhang,
                    np.where(x > source['lbp_m'], fore, x * between_perpendiculars))


def requested_lightweight(config):
    values = config.get('design', {}).get('target_parameters', {})
    if 'lightweight_t' in values:
        return float(values['lightweight_t'])
    if 'displacement_t' in values and 'deadweight_t' in values:
        mass = float(values['displacement_t'] - values['deadweight_t'])
        if mass <= 0:
            raise ValueError('displacement_t - deadweight_t must be positive for LW0')
        return mass
    return None


def lightweight_value(config):
    value = requested_lightweight(config)
    if value is not None:
        return value, 'design.target_parameters'
    loading = config.get('loading') or {}
    components = loading.get('lightweight_components')
    if components:
        if all('mass_t' in item and 'geometry_id' not in item for item in components):
            return math.fsum(float(item['mass_t']) for item in components), 'loading.lightweight_components'
    else:
        item = loading.get('lightweight')
        if item and 'mass_t' in item and 'geometry_id' not in item:
            return float(item['mass_t']), 'loading.lightweight'
    return None, 'not_supplied'


def principal_summary(ctx, scantling_point=None):
    dimensions = ctx.data[3]['dimensions']
    ts = dimensions['scantling_draft_m']
    design = ctx.config['design']
    requested_dimensions = design.get('target_dimensions', {})
    requested_parameters = design.get('target_parameters', {})
    point = scantling_point if scantling_point is not None else ctx.hydro().evaluate(ts)
    light, light_source = lightweight_value(ctx.config)
    calculated = dict(displacement_t=point['DISP'], block_coefficient=point['CB'],
                      lightweight_t=light, deadweight_t=None if light is None else point['DISP'] - light)
    rows = []
    for key, label, unit in DIMENSIONS + PARAMETERS:
        if key in calculated:
            supplied, value = requested_parameters.get(key), calculated[key]
        else:
            supplied, value = requested_dimensions.get(key), dimensions[key]
        rows.append(dict(parameter=key, label=label, unit=unit, input_value=supplied,
                         calculated_value=value, adopted_value=value if supplied is None else supplied,
                         difference=None if supplied is None or value is None else value - supplied))
    rho = ctx.config['environment']['water_density_t_m3']
    displacement = requested_parameters.get('displacement_t')
    deadweight = requested_parameters.get('deadweight_t')
    lightweight = requested_parameters.get('lightweight_t')
    cb = requested_parameters.get('block_coefficient')
    cb_displacement = None if cb is None else rho * dimensions['lbp_m'] * dimensions['beam_m'] * ts * cb
    mass_error = None
    if displacement is not None and lightweight is not None and deadweight is not None:
        mass_error = displacement - lightweight - deadweight
    summary = dict(reference_draft_m=ts, water_density_t_m3=rho, inputs=requested_parameters,
                   calculated=calculated, lightweight_source=light_source, rows=rows,
                   input_mass_balance_error_t=mass_error, displacement_implied_by_input_cb_t=cb_displacement,
                   input_displacement_minus_cb_implied_t=None if displacement is None or cb_displacement is None
                   else displacement - cb_displacement,
                   cb_basis='Moulded volume / (LBP * B * Ts)')
    if 'target_deadweight_t' in design:
        summary['deadweight_balance'] = deadweight_balance(ctx, point, light, rows)
    return summary


def summer_design_draft(draft, design):
    """按厘米向上取值，避免拟定水线的载重量不足。平衡求根仍用原精度。"""
    if draft is None or not design.get('sizing', {}).get('centimetre_design'):
        return draft
    return math.ceil(draft*100 - 1e-7)/100


def deadweight_balance(ctx, scantling_point, lightweight_t, rows):
    if lightweight_t is None or lightweight_t <= 0:
        raise ValueError('载重量反算需要空船重量，请填写 design.target_parameters.lightweight_t 或全局空船重量。')
    target = float(ctx.config['design']['target_deadweight_t'])
    required = lightweight_t + target
    point, limit, iterations = ctx.hydro().solve_upright_draft(required, scantling_point)
    draft = point['draft_m'] if point else None
    summer = summer_design_draft(draft, ctx.config['design'])
    summer_dwt = ctx.hydro().evaluate(summer)['DISP'] - lightweight_t if point else None
    displacement = point['DISP'] if point else None
    deadweight = displacement - lightweight_t if point else None
    margin = scantling_point['DISP'] - required
    cb = point['CB'] if point else None
    for key, label, unit, supplied, value in (
        ('target_deadweight_t', '目标载重量', 't', target, deadweight),
        ('target_displacement_t', '目标载重平浮排水量', 't', required, displacement),
        ('target_draft_m', '目标载重平浮吃水', 'm', None, draft),
        ('summer_draft_m', '拟定夏季吃水', 'm', None, summer),
        ('summer_deadweight_t', '拟定夏季载重量', 't', None, summer_dwt),
        ('target_draft_cb', '目标载重平浮方形系数 Cb', '—', None, cb),
        ('scantling_deadweight_margin_t', '结构吃水载重余量', 't', None, margin),
    ):
        rows.append(dict(parameter=key, label=label, unit=unit, input_value=supplied,
                         calculated_value=value, adopted_value=value,
                         difference=None if supplied is None or value is None else value - supplied))
    return dict(status='balanced' if point else 'above_limit',
                target_deadweight_t=target, lightweight_t=lightweight_t,
                required_displacement_t=required, displacement_t=displacement, deadweight_t=deadweight,
                draft_m=draft, summer_draft_m=summer, summer_deadweight_t=summer_dwt, block_coefficient=cb, iterations=iterations,
                residual_t=None if point is None else displacement - required,
                upper_draft_m=limit['draft_m'], upper_deadweight_t=limit['DISP'] - lightweight_t,
                scantling_deadweight_margin_t=margin)
