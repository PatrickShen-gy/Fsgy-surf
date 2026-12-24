"""Fuel mass balance over a voyage at the matched continuous service power."""
import math

import numpy as np


def calculate_endurance(point, engine, settings, blocks, departure, arrival):
    speed = point['speed_kn']
    distance = settings['target_distance_nm']
    duration = distance/speed
    power = point['brake_power_kW']
    loads, rates = np.asarray(engine['sfoc_curve'], float).T
    fraction = power/engine['smcr_kW']
    if not loads[0] <= fraction <= loads[-1]:
        raise ValueError('续航工况的主机负荷超出比油耗表范围')
    sfoc = float(np.interp(fraction, loads, rates))
    contingency = settings['consumption_margin_fraction']
    auxiliary_power = settings['auxiliary_electrical_load_kW']/settings['generator_efficiency']
    departure_items = {r.get('geometry_id'): r for r in departure['items'] if r.get('geometry_id')}
    arrival_items = {r.get('geometry_id'): r for r in arrival['items'] if r.get('geometry_id')}
    main_rate = power*sfoc/1e6
    aux_rate = auxiliary_power*settings['auxiliary_sfoc_g_kWh']/1e6
    fuels, tanks = [], []
    for purpose, rate in [('fuel_oil', main_rate), ('diesel_oil', aux_rate)]:
        group = [r for r in blocks if r['purpose']==purpose]
        if not group:
            raise ValueError(f'续航校核缺少 {purpose} 舱室')
        group_rows = []
        for space in group:
            ident = space['id']
            dep_item, arr_item = departure_items.get(ident, {}), arrival_items.get(ident, {})
            density = dep_item.get('density_t_m3', arr_item.get('density_t_m3', settings['fuel_density_t_m3'][purpose]))
            limit = dep_item.get('maximum_fill_fraction', settings['maximum_fill_fraction'])
            group_rows.append(dict(tank_id=ident, fuel=purpose, density_t_m3=density,
                net_volume_m3=space['net_volume_m3'], maximum_fill_fraction=limit,
                maximum_mass_t=space['net_volume_m3']*density*limit,
                departure_mass_t=dep_item.get('mass_t', 0.), arrival_reserve_t=arr_item.get('mass_t', 0.)))
        tanks.extend(group_rows)
        capacity = math.fsum(r['maximum_mass_t'] for r in group_rows)
        current = math.fsum(r['departure_mass_t'] for r in group_rows)
        reserve = math.fsum(r['arrival_reserve_t'] for r in group_rows)
        nominal = duration*rate
        consumption = nominal*(1+contingency)
        required = consumption+reserve
        fuels.append(dict(fuel=purpose, nominal_rate_t_h=rate, nominal_consumption_t=nominal,
                          voyage_allowance_t=consumption-nominal, arrival_reserve_t=reserve,
                          required_departure_t=required, planned_departure_t=current,
                          maximum_storable_mass_t=capacity,
                          loading_margin_t=current-required, capacity_margin_t=capacity-required,
                          loaded_range_nm=max(0., current-reserve)*speed/(rate*(1+contingency)),
                          tank_limited_range_nm=max(0., capacity-reserve)*speed/(rate*(1+contingency)),
                          loading_meets_target=current >= required, tanks_meet_target=capacity >= required))
    return dict(target_distance_nm=distance, voyage_speed_kn=speed, voyage_duration_h=duration,
                main_engine_power_kW=power, main_engine_load_fraction=fraction, main_sfoc_g_kWh=sfoc,
                auxiliary_electrical_load_kW=settings['auxiliary_electrical_load_kW'],
                auxiliary_brake_power_kW=auxiliary_power,
                generator_efficiency=settings['generator_efficiency'],
                auxiliary_sfoc_g_kWh=settings['auxiliary_sfoc_g_kWh'],
                consumption_margin_fraction=contingency,
                limiting_fuel=min(fuels,key=lambda r:r['loaded_range_nm'])['fuel'],
                available_range_nm=min(r['loaded_range_nm'] for r in fuels),
                tank_limited_range_nm=min(r['tank_limited_range_nm'] for r in fuels),
                meets_target=all(r['loading_meets_target'] for r in fuels),
                fuels=fuels, tanks=tanks)
