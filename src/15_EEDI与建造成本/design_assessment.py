"""15: 生成能效与建造成本的专题报告和数据表。"""
from html import escape

from construction_cost import estimate_cost
from eedi import calculate_eedi
from fsgy_surf.config.case import positive
from fsgy_surf.io.files import save_json, write_csv
from fsgy_surf.reporting.html import table
from report_layout import document


def write_report(ctx, eedi, cost):
    body = '<h3>EEDI 参考状态和机桨工作点</h3>'
    body += f'<p>{escape(eedi["draft_basis"])}。参考航速按所选机桨在静水、深水、平浮状态求解。</p>'
    body += table([{'吃水 / m': eedi['summer_draft_m'], '排水量 / t': eedi['displacement_t'],
                    '空船重量 / t': eedi['lightship_t'], '载重量 / t': eedi['capacity_dwt_t'],
                    '主机': eedi['main_engine'], '螺旋桨': eedi['propeller'],
                    '75% SMCR / kW': eedi['main_reference_power_kW'], '参考航速 / kn': eedi['vref_kn']}])
    body += '<h3>EEDI 达到值与限值</h3><p class="note">EEDI 仅用于计算和比较，不参与设计校核、方案筛选或寻优排序。</p>'
    body += table([{'设备': row['role'], '燃料': {'HFO':'重燃油（HFO）','MDO':'船用柴油（MDO）','LFO':'轻燃油（LFO）'}.get(row['fuel'],row['fuel']), '功率 / kW': row['power_kW'],
                    '比油耗 / g/kWh': row['sfoc_g_kWh'], '碳转换系数': row['cf'],
                    '排放量 / kg/h': row['co2_g_h']/1000, '比油耗依据': ('主机产品手册，标称工况比油耗。' if row['sfoc_basis'].startswith('Everllence') else '') + row['sfoc_basis']}
                   for row in eedi['emission_terms']])
    body += ('<div class="formula">EEDI = 总二氧化碳排放率 / (f<sub>i</sub> × f<sub>c</sub> × 载重量 × 参考航速)</div>'
             '<p>排放率取 g/h，载重量取 t，参考航速取 kn。'
             '主机按 75% SMCR，辅机按导则经验功率。无轴带发电机、轴带电动机及节能抵扣，其他修正系数取 1。</p>')
    body += table([{'修正系数 fi': eedi['fi'], '修正系数 fc': eedi['fc'],
                    '基准值 / g CO₂/(t·海里)': eedi['reference_g_t_nm'],
                    '第三阶段降低率 / %': 100*eedi['reduction_fraction'],
                    '达到值 / g CO₂/(t·海里)': eedi['attained_g_t_nm'],
                    '限值 / g CO₂/(t·海里)': eedi['required_g_t_nm'],
                    '限值减达到值 / g CO₂/(t·海里)': eedi['margin_g_t_nm'],
                    '相对限值偏差 / %': eedi['excess_percent']}])
    body += (f'<h3>建造成本概算</h3><p>{escape(str(cost["price_year"]))} 年价格口径。'
             f'{escape(cost["price_basis"])}。{escape(cost["scope"])}</p>')
    body += table([{'类别': row['category'], '分项': row['name'], '工程量': row['quantity'],
                    '单位': row['unit'], '工程量依据': row['quantity_basis'],
                    '单价 / 元': row['unit_price_CNY'], '合价 / 万元': row['amount_CNY']/10000}
                   for row in cost['items']])
    body += table([{'直接费用 / 万元': cost['direct_CNY']/10000, '不可预见费率 / %': 100*cost['contingency_fraction'],
                    '不可预见费 / 万元': cost['contingency_CNY']/10000,
                    '建造概算 / 万元': cost['total_CNY']/10000,
                    '单位载重量造价 / 元/t': cost['unit_cost_CNY_per_dwt']}])
    body += ('<h3>EEDI 计算依据</h3>'
             '<p><a href="https://wwwcdn.imo.org/localresources/en/KnowledgeCentre/IndexofIMOResolutions/MEPCDocuments/MEPC.364%2879%29.pdf">'
             'IMO MEPC.364(79) EEDI 计算导则</a> · '
             '<a href="https://wwwcdn.imo.org/localresources/en/KnowledgeCentre/IndexofIMOResolutions/MEPCDocuments/MEPC.328%2876%29.pdf">'
             'MARPOL 附则 VI 第 24 条</a></p>')
    path = ctx.output(15)/'assessment.html'
    links = [('eedi.csv', 'EEDI 计算结果'), ('eedi_emissions.csv', '主辅机排放分项'),
             ('construction_cost.csv', '建造成本明细'), ('assessment.json', '完整计算数据')]
    name = ctx.config.get('name', ctx.case_dir.name)
    path.write_text(document(name, 'EEDI 与建造成本', {15: body}, ctx.data[3]['dimensions'], links),
                    encoding='utf-8')
    return path


def run(ctx):
    settings = ctx.config['design_assessment']
    powering = ctx.data[14]
    engine = powering['selected_engine']
    if engine is None:
        raise ValueError('第 14 步未选出可用机桨组合，无法核算参考航速和主机造价。')
    holds = [space for space in ctx.data[3]['compartments'] if space['category'] == 'cargo']
    eedi = calculate_eedi(ctx, settings['eedi'], engine, powering['selected_propeller'], holds)
    cost_settings = settings['cost']
    quantities = dict(
        steel_mass_t=(positive(cost_settings['steel_mass_t'], '船体钢料估算重量'), 't',
                      cost_settings['steel_mass_basis']),
        engine_smcr_kW=(engine['smcr_kW'], 'kW', engine['model'] + ' 选定 SMCR'),
        hatch_count=(len(holds), '套', '每个货舱一个液压折叠舱盖'),
        crane_count=(max(len(holds)-1, 0), '台', '相邻货舱之间设一台甲板吊机'),
    )
    cost = estimate_cost(cost_settings, quantities, eedi['capacity_dwt_t'])
    out = ctx.output(15)
    write_csv(out/'eedi.csv', [{key: value for key, value in eedi.items()
                               if key not in ('emission_terms', 'operating_point', 'hull_inputs')}])
    write_csv(out/'eedi_emissions.csv', eedi['emission_terms'])
    write_csv(out/'construction_cost.csv', cost['items'] + [
        dict(category='汇总', name=label, amount_CNY=cost[key]) for label, key in
        [('直接费用', 'direct_CNY'), ('不可预见费', 'contingency_CNY'), ('建造概算', 'total_CNY')]])
    result = dict(eedi=eedi, cost=cost, report_file=str(write_report(ctx, eedi, cost)))
    save_json(out/'assessment.json', result)
    return result
