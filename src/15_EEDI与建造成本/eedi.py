"""常规单机机械推进散货船的设计阶段 EEDI 估算。"""
import numpy as np

from fsgy_surf.config.case import positive
from holtrop_resistance import HoltropResistance, hull_inputs
from powering import matching_curve, open_water_catalogue, speed_grid
from propeller_matching import Propeller, at_brake_power


SEA_WATER_DENSITY_T_M3 = 1.025
MAIN_LOAD_FRACTION = 0.75
FUEL_FACTORS = {'HFO': 3.114, 'LFO': 3.151, 'MDO': 3.206}


def summer_condition(ctx, settings):
    hydro = ctx.data[5]
    lightweight = hydro['principal_particulars']['calculated']['lightweight_t']
    if lightweight is None:
        raise ValueError('EEDI 需要全船空船重量，请填写 design.target_parameters.lightweight_t。')
    density_ratio = SEA_WATER_DENSITY_T_M3 / ctx.config['environment']['water_density_t_m3']
    scantling = hydro['scantling_point']
    if 'summer_draft_m' in settings:
        draft = positive(settings['summer_draft_m'], 'design_assessment.eedi.summer_draft_m')
        if draft > scantling['draft_m']:
            raise ValueError('EEDI 夏季载重线吃水超过结构吃水。')
        point = ctx.hydro().evaluate(draft)
        draft_basis = '算例指定的夏季载重线吃水'
    elif ctx.config['design'].get('sizing',{}).get('centimetre_design') and density_ratio == 1.:
        draft = hydro['principal_particulars']['deadweight_balance']['summer_draft_m']
        if draft is None or draft > scantling['draft_m']:
            raise ValueError('拟定夏季吃水超出结构吃水范围')
        point = ctx.hydro().evaluate(draft)
        draft_basis = '采用厘米取值后的拟定夏季载重线，重新计算容量和航速'
    else:
        target = ctx.config['design'].get('target_deadweight_t')
        if target is None:
            raise ValueError('EEDI 需要夏季载重线吃水或设计目标载重量。')
        target_displacement = (lightweight + target) / density_ratio
        point, _, _ = ctx.hydro().solve_upright_draft(target_displacement, scantling)
        if point is None:
            raise ValueError('目标载重量超过结构吃水或甲板入水限制，无法确定 EEDI 吃水。')
        draft_basis = '目标载重量对应的平浮吃水，作为课程拟定夏季吃水'
    if point['deck_limit_reached']:
        raise ValueError('EEDI 吃水已经到达主体甲板入水限制。')
    displacement = point['DISP'] * density_ratio
    return dict(summer_draft_m=point['draft_m'], draft_basis=draft_basis, trim_m=0.,
                water_density_t_m3=SEA_WATER_DENSITY_T_M3, displacement_t=displacement,
                lightship_t=lightweight, capacity_dwt_t=displacement - lightweight)


def fuel_term(role, power, fuel, sfoc, source):
    if fuel not in FUEL_FACTORS:
        raise ValueError(f'{role} EEDI 燃料须选择 HFO、LFO 或 MDO。')
    sfoc = positive(sfoc, f'{role} EEDI 比油耗')
    cf = FUEL_FACTORS[fuel]
    return dict(role=role, power_kW=power, fuel=fuel, sfoc_g_kWh=sfoc, cf=cf,
                co2_g_h=power * sfoc * cf, sfoc_basis=source)


def calculate_index(capacity, speed, co2_rate, cargo_volume, fi):
    if capacity < 10000:
        raise ValueError('第 15 步散货船第三阶段限值适用于载重量不低于 10,000 t 的算例。')
    reference = 961.79 * capacity**(-0.477)
    reduction = 0.30 * min(1., (capacity - 10000)/10000)
    required = reference * (1 - reduction)
    ratio = capacity / cargo_volume
    fc = ratio**(-0.15) if ratio < 0.55 else 1.
    attained = co2_rate / (fi * fc * capacity * speed)
    return dict(phase=3, reduction_fraction=reduction, reference_g_t_nm=reference,
                attained_g_t_nm=attained, required_g_t_nm=required, cargo_volume_m3=cargo_volume,
                dwt_to_cargo_volume_t_m3=ratio, fi=fi, fc=fc,
                margin_g_t_nm=required - attained,
                excess_percent=100 * (attained / required - 1.),
                usage='comparison_only')


def calculate_eedi(ctx, settings, engine, selected_propeller, holds):
    condition = summer_condition(ctx, settings)
    capacity = condition['capacity_dwt_t']
    propulsion = ctx.config['powering']
    ident = selected_propeller['id']
    hull = hull_inputs(ctx, condition['summer_draft_m'], 0., propulsion['resistance'])
    hull['density_kg_m3'] = 1000 * SEA_WATER_DENSITY_T_M3
    propeller = Propeller(ident, open_water_catalogue()[ident], propulsion['shaft'])
    mcr = engine['smcr_kW']
    main_power = MAIN_LOAD_FRACTION * mcr
    solve = matching_curve(propeller, HoltropResistance(hull))
    point = at_brake_power(solve, speed_grid(propulsion), main_power)
    if point is None:
        raise ValueError('EEDI 参考功率超出当前有效机桨曲线，请核对 powering.speed_grid_kn 和所选桨谱。')

    if 'main_sfoc_g_kWh' in settings:
        main_sfoc = settings['main_sfoc_g_kWh']
        main_source = settings.get('main_sfoc_basis', '算例输入的 75% MCR 比油耗')
    else:
        fractions, sfoc_values = np.asarray(engine['sfoc_curve'], dtype=float).T
        if not fractions[0] <= MAIN_LOAD_FRACTION <= fractions[-1]:
            raise ValueError('主机比油耗曲线未覆盖 EEDI 的 75% MCR 工作点。')
        main_sfoc = float(np.interp(MAIN_LOAD_FRACTION, fractions, sfoc_values))
        main_source = engine['source']
    auxiliary_power = 0.05 * mcr if mcr < 10000 else 0.025 * mcr + 250
    auxiliary_sfoc = settings.get('auxiliary_sfoc_g_kWh',
                                  propulsion['endurance']['auxiliary_sfoc_g_kWh'])
    emissions = [
        fuel_term('主机', main_power, settings['main_fuel'], main_sfoc, main_source),
        fuel_term('辅机', auxiliary_power, settings['auxiliary_fuel'], auxiliary_sfoc,
                  settings.get('auxiliary_sfoc_basis', '算例辅机比油耗初估')),
    ]
    csr = settings.get('apply_csr_correction', False)
    if type(csr) is not bool:
        raise ValueError('design_assessment.eedi.apply_csr_correction 须为布尔值。')
    fi = 1. + 0.08 * condition['lightship_t'] / capacity if csr and capacity > 0 else 1.
    cargo_volume = sum(hold['net_volume_m3'] for hold in holds)
    if cargo_volume <= 0:
        raise ValueError('EEDI 需要正的货舱总容积。')
    co2_rate = sum(row['co2_g_h'] for row in emissions)
    index = calculate_index(capacity, point['speed_kn'], co2_rate, cargo_volume, fi)
    return dict(**condition, **index, rate_co2_g_h=co2_rate,
                main_engine=engine['model'], propeller=ident, smcr_kW=mcr,
                main_reference_power_kW=main_power, auxiliary_reference_power_kW=auxiliary_power,
                vref_kn=point['speed_kn'], csr_correction_applied=csr,
                emission_terms=emissions, operating_point=point, hull_inputs=hull)
