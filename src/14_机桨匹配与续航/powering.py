"""Stage 14: resistance, engine and propeller matching, and voyage fuel balance."""
from functools import lru_cache
from pathlib import Path
import math

import numpy as np

from fsgy_surf.io.files import read_json, save_json, write_csv
from fsgy_surf.reporting.html import chart, table
from report_layout import document
from holtrop_resistance import HoltropResistance, hull_inputs
from propeller_matching import Propeller, at_brake_power, layout_candidates
from voyage_endurance import calculate_endurance


CONDITIONS = {'DESIGN': '设计吃水', 'SCANTLING': '结构吃水', 'BALLAST': '压载出港', 'VOYAGE': '满载出港'}
FUELS = {'fuel_oil': '主机燃油', 'diesel_oil': '辅机柴油'}


def matching_curve(propeller, model):
    @lru_cache(maxsize=256)
    def calculate(speed_kn):
        resistance = model.at_speed(speed_kn)
        match = propeller.match(resistance, model.hull)
        return dict(resistance, **match) if match is not None else None
    return calculate


def open_water_catalogue():
    return read_json(Path(__file__).with_name('open_water.json'))


def speed_grid(settings):
    lower, upper, step = settings['speed_grid_kn']
    return np.unique(np.r_[np.arange(lower, upper, step), upper, settings['target_speed_kn']]).tolist()


def select_pair(settings, model, speeds):
    catalogue = open_water_catalogue()
    engine = settings['engine']
    service_fraction = settings['service_power_fraction']
    rated_step = engine['smcr_step_kW']
    trials, layouts, feasible = [], [], []
    for ident in settings['propeller_ids']:
        prop = Propeller(ident, catalogue[ident], settings['shaft'])
        solve = matching_curve(prop, model)
        target = solve(settings['target_speed_kn'])
        trial = dict(propeller=ident, **prop.data, accepted=False)
        trials.append(trial)
        if target is None:
            trial['status'] = '目标转速点超出桨谱'
            continue
        smcr = rated_step*math.ceil(target['brake_power_kW']/(service_fraction*rated_step))
        nominal = at_brake_power(solve, speeds, smcr)
        service = at_brake_power(solve, speeds, smcr*service_fraction)
        trial.update(target_brake_power_kW=target['brake_power_kW'], target_rpm=target['propeller_rpm'],
                     target_minimum_blade_area_ratio=target['minimum_blade_area_ratio'], smcr_kW=smcr)
        if nominal is None or service is None:
            trial['status'] = '额定或持续服务功率点超出所算航速与桨谱范围'
            continue
        candidates = layout_candidates(engine, nominal['propeller_rpm'], smcr)
        layouts.extend(dict(propeller=ident, **c) for c in candidates)
        selected = next((c for c in candidates if c['layout_met']), None)
        trial.update(smcr_rpm=nominal['propeller_rpm'], csr_speed_kn=service['speed_kn'],
                     csr_rpm=service['propeller_rpm'], smcr_minimum_blade_area_ratio=nominal['minimum_blade_area_ratio'],
                     smcr_blade_area_margin=nominal['blade_area_margin'],
                     engine_model=selected['model'] if selected else None)
        failures = []
        if selected is None:
            failures.append('主机额定点超出选型图')
        if min(service['blade_area_margin'],nominal['blade_area_margin']) < 0:
            failures.append('Keller 盘面比不足')
        if nominal['tip_immersion_m'] <= 0:
            failures.append('桨尖未完全浸没')
        trial['status'] = '、'.join(failures) if failures else '满足方案筛选'
        if not failures:
            trial['accepted'] = True
            feasible.append((prop, selected, target, nominal, service))
    pair = min(feasible,key=lambda r:(r[1]['smcr_kW'],r[1]['cylinders'])) if feasible else None
    return pair, trials, layouts


def write_performance_report(ctx, result, resistance, matched):
    def series(rows, key):
        curves = []
        for condition, label in CONDITIONS.items():
            points = [row for row in rows if row['condition']==condition]
            if points:
                curves.append((label,[row['speed_kn'] for row in points],[row[key] for row in points]))
        return curves

    body = '<h3>静水阻力与功率</h3><div class="plots">'
    for rows, key, label, unit in [(resistance,'total_resistance_kN','总阻力','kN'),
                                   (resistance,'effective_power_kW','有效功率','kW'),
                                   (matched,'brake_power_kW','主机制动功率','kW')]:
        if rows:
            body += chart(label, series(rows,key), '航速 / kn', unit)
    body += '</div>'
    engine = result['selected_engine']
    if engine:
        propeller = result['selected_propeller']
        body += '<h3>主机与螺旋桨</h3>'+table([{'主机':engine['model'], 'SMCR / kW':engine['smcr_kW'],
             'SMCR / r/min':engine['smcr_rpm'], 'CSR / kW':engine['csr_kW'], '桨谱':propeller['id'],
             '桨径 / m':propeller['diameter_m'], '螺距比':propeller['pitch_ratio'], '盘面比':propeller['blade_area_ratio']}])
        body += table([{'状态':CONDITIONS[r['condition']], '工作点':{'CSR':'持续服务功率（CSR）','SMCR':'选定最大持续功率（SMCR）'}.get(r['point'],r['point']), '航速 / kn':r['speed_kn'],
                        '转速 / r/min':r['propeller_rpm'], '阻力 / kN':r['total_resistance_kN'],
                        '功率 / kW':r['brake_power_kW'], '最小盘面比':r['minimum_blade_area_ratio'],
                        '桨尖浸深 / m':r['tip_immersion_m']} for r in result['operating_points']])
    else:
        body += '<h3>机桨筛选</h3><p>当前候选中无同时满足主机选型范围和桨盘面比要求的组合。</p>'
    fuel = result['endurance']
    if fuel:
        body += '<h3>续航和储油</h3>'+table([{'工况':'满载出港', 'CSR 航速 / kn':fuel['voyage_speed_kn'],
                '目标航程 / n mile':fuel['target_distance_nm'], '按出港配载的航程 / n mile':fuel['available_range_nm'],
                '目标航时 / h':fuel['voyage_duration_h'], '结论':'满足' if fuel['meets_target'] else '需调整装油量'}])
        body += table([{'燃油':FUELS[r['fuel']], '航行耗油 / t':r['nominal_consumption_t'],
                        '航行用量裕度 / t':r['voyage_allowance_t'], '到港留油 / t':r['arrival_reserve_t'],
                        '出港需油 / t':r['required_departure_t'], '现配油 / t':r['planned_departure_t'],
                        '油舱可装 / t':r['maximum_storable_mass_t']} for r in fuel['fuels']])
        body += table([{'主机比油耗 / g/kWh':fuel['main_sfoc_g_kWh'],
                        '辅机电负荷 / kW':fuel['auxiliary_electrical_load_kW'],
                        '发电机效率':fuel['generator_efficiency'],
                        '辅机比油耗 / g/kWh':fuel['auxiliary_sfoc_g_kWh'],
                        '航行用量裕度':fuel['consumption_margin_fraction']}])
    links = [('hull_inputs.csv','船型和浮态输入'),('resistance.csv','阻力曲线'),
             ('propeller_candidates.csv','机桨候选'),('engine_layout.csv','主机额定点核对')]
    if engine:
        links.extend([('power_curves.csv','匹配功率曲线'),('operating_points.csv','工况工作点')])
    if fuel:
        links.extend([('fuel_balance.csv','续航与燃油平衡'),('fuel_tanks.csv','分舱油量')])
    body += ('<h3>计算条件</h3><p>采用 Holtrop–Mennen 静水阻力和敞水推力、扭矩曲线。'
             '压载曲线按出港浮态计算，续航按满载出港浮态和持续服务功率估算。</p>')
    path = ctx.output(14)/'performance.html'
    name = ctx.config.get('name',ctx.case_dir.name)
    path.write_text(document(name, '机桨匹配与续航', {14:body}, ctx.data[3]['dimensions'], links),encoding='utf-8')
    return path


def run(ctx):
    settings = ctx.config['powering']
    cases = {row['case_id']:row['calculated'] for row in ctx.data[8]['cases']}
    departure_id, arrival_id = settings['voyage_departure_case_id'], settings['voyage_arrival_case_id']
    ballast, voyage = cases[settings['ballast_case_id']], cases[departure_id]
    design = ctx.data[5]
    drafts = dict(DESIGN=(design['design_point']['draft_m'],0.),
                  SCANTLING=(design['scantling_point']['draft_m'],0.),
                  BALLAST=(ballast['T_m'],ballast['trim_m']), VOYAGE=(voyage['T_m'],voyage['trim_m']))
    models = {key:HoltropResistance(hull_inputs(ctx, draft, trim, settings['resistance']))
              for key,(draft,trim) in drafts.items()}
    speeds = speed_grid(settings)
    pair, trials, layouts = select_pair(settings, models['DESIGN'], speeds)
    result = dict(target_speed_kn=settings['target_speed_kn'],
                  resistance_method='Holtrop–Mennen 1982', conditions={key:dict(model.hull,
                      length_run_m=model.run_length_m, entrance_angle_deg=model.entrance_angle_deg)
                      for key,model in models.items()}, selected_engine=None, selected_propeller=None,
                  assumptions=dict(settings['shaft']), operating_points=[], endurance=None)
    resistance = [dict(condition=key,**model.at_speed(speed)) for key,model in models.items() for speed in speeds]
    matched = []
    out = ctx.output(14)
    if pair:
        prop, engine, target, nominal, service = pair
        engine.update(csr_kW=engine['smcr_kW']*settings['service_power_fraction'],
                      sfoc_curve=settings['engine']['sfoc_curve'], source=settings['engine']['source'])
        result.update(selected_engine=engine, selected_propeller=dict(id=prop.name,**prop.data),
                      design_target=target, design_csr=service, design_smcr=nominal)
        services = {}
        for key, model in models.items():
            solve = matching_curve(prop, model)
            for speed in speeds:
                point = solve(speed)
                if point:
                    matched.append(dict(condition=key,**point))
            services[key] = at_brake_power(solve, speeds, engine['csr_kW'])
            for role, point in [('目标航速',solve(settings['target_speed_kn'])),('CSR',services[key])]:
                if point:
                    result['operating_points'].append(dict(condition=key,point=role,**point))
        voyage_point = services['VOYAGE']
        if voyage_point:
            weights = {row['case_id']:row for row in ctx.data[7]['cases']}
            fuel = calculate_endurance(voyage_point, engine, settings['endurance'], ctx.data[3]['compartments'],
                                       weights[departure_id], weights[arrival_id])
            result['endurance'] = fuel
            write_csv(out/'fuel_balance.csv',fuel['fuels'])
            write_csv(out/'fuel_tanks.csv',fuel['tanks'])
    write_csv(out/'resistance.csv',resistance)
    write_csv(out/'hull_inputs.csv',[dict(condition=key,**inputs) for key,inputs in result['conditions'].items()])
    write_csv(out/'propeller_candidates.csv',trials)
    write_csv(out/'engine_layout.csv',layouts)
    write_csv(out/'power_curves.csv',matched)
    write_csv(out/'operating_points.csv',result['operating_points'])
    if result['endurance'] is None:
        for name in ('fuel_balance.csv','fuel_tanks.csv'):
            (out/name).unlink(missing_ok=True)
    result['report_file'] = str(write_performance_report(ctx, result, resistance, matched))
    save_json(out/'performance.json',result)
    return result
