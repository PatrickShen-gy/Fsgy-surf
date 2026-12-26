"""从本次计算结果生成 C 组技术规格与设计依据。"""
from html import escape
from shapely.geometry import Point
from fsgy_surf.io.files import read_json
from fsgy_surf.reporting.html import table


def technical_sections(ctx):
    data = ctx.data
    spec = ctx.config.get('drawings', {}).get('technical_specification')
    if not spec or not data.get(13, {}).get('arrangement_file'):
        return {}
    layout = read_json(data[13]['arrangement_file'])
    sections = {}
    marks = ''.join(f'<p>{escape(mark)}</p>' for mark in spec['class_marks'])
    sections[1] = (
        f"<h3>船型、用途与航区</h3><p>{escape(spec['ship_type'])}{escape(spec['service'])}</p>"
        '<h3>拟申请的中国船级社入级符号与附加标志</h3>'+marks+
        '<p>Bulk Carrier 表示散货船，Double Side Skin 表示双舷侧结构。BC-A 对应第 2、4 号货舱可空舱的隔舱装载条件。入级标志 CSR 指共同结构规范，主机 CSR 指持续服务功率。</p>'
        '<h3>设计依据与拟办证书</h3>'
        '<p>按指导书 §2.7～2.9，采用《国际航行海船法定检验技术规则》（2014）、CCS《钢质海船入级规范》'
        '及《材料与焊接规范》（2026）和变更通告、《船舶与海上设施起重设备规范》（2007）。</p>'
        '<p>适用文件包括 SOLAS（指导书指定 2023）、1966 年国际载重线公约及 1988 年议定书、1972 年国际海上避碰规则、1969 年国际船舶吨位丈量公约、'
        'IMO A.749(18) 与 2008 年国际完整稳性规则、MARPOL、防污底系统公约、国际散装谷物安全装运规则、'
        '国际海运固体散装货物规则和 2006 年海事劳工公约。MARPOL 按适用修正案执行。</p>'
        '<p>拟办证书包括入级证书、国际吨位证书（1969）、货船构造安全证书、国际载重线证书及适用的安全设备、'
        '无线电和防污染证书。</p>')
    hull = data[3]
    if hull.get('bulbous_bow_file'):
        bulb = read_json(hull['bulbous_bow_file'])
        val = bulb['validation']
        x, y, z = val['worst_point_xyz_m']
        sections[3] = (
            '<h3>球鼻艏拟合与过渡</h3><p>按母型水线和中纵剖面拟合球鼻艏。过渡区采用端点斜率为零的三次权重，'
            '逐步衔接母型映射曲面与拟合曲面。下表为母型纵向坐标误差。</p>'+
            table([{'区域':label, '点数':r['count'], '均方根误差 / m':r['rmse_m'], '最大绝对误差 / m':r['max_abs_error_m']}
                   for label,r in [('全部验证点',val),('核心区',val['core'])]])+
            f'<p>最大偏差位于母型距艉垂线 {x:.3f} m、距中线 {abs(y):.3f} m、高于基线 {z:.3f} m 处。'
            '该处位于拟合区上缘，型线复核时重点查看邻近水线和纵剖线。</p>')
    if 5 in data:
        hydro = data[5]
        balance = hydro['principal_particulars']['deadweight_balance']
        sections[5] = '<h3>吃水和载重量</h3>'+table([{
            '设计吃水 / m':hydro['design_point']['draft_m'], '拟定夏季吃水 / m':balance['summer_draft_m'],
            '结构吃水 / m':hydro['scantling_point']['draft_m'], '夏季载重量 / t':balance['summer_deadweight_t']}])
    holds = sorted((r for r in hull['compartments'] if r['category']=='cargo'), key=lambda r:r['id'])
    total = sum(r['net_volume_m3'] for r in holds)
    sections[6] = ('<h3>散装舱容</h3><p>货舱边界已扣除双层底和边舱占用空间。净容积系数为课程估算值，'
                   '用于扣除未显式建模的局部构件占容。计算载货量时按各货种积载因数折算。</p>'+
                   table([{'货舱':r['name'],'几何容积 / m³':r['volume_m3'],'净容积系数':r['net_volume_ratio'],
                           '扣除 / m³':r['volume_m3']-r['net_volume_m3'],'散装容积 / m³':r['net_volume_m3']} for r in holds])+
                   f'<p>总散装容积 {total:,.2f} m³。</p>')
    if 7 in data:
        cases = data[7]['cases']
        lw = cases[0]['calculated']['lightweight']
        mother = spec['mother_lightweight_t']
        sections[7] = (
            f'<h3>空船重量估算</h3><p>以母型装载手册第 333 页的 {mother:,.2f} t 为基准，'
            f'按本船采用的空船重量 {lw["mass_t"]:,.2f} t 分配各分项，质量比为 {lw["mass_t"]/mother:.6f}。'
            '该比例用于分配已选定的总量。沿用母型分项垂向重心，纵向位置按垂线间长比例换算。'
            '吊机、舱盖和机电设备已包含在空船估算中，设备更换时按净增减量调整重量及力矩。</p>'+
            table([{'分项数':lw['item_count'],'距艉垂线 / m':lw['LCG_m'],'横向重心 / m':lw['TCG_m'],'距基线 / m':lw['KG_m']}]))
        full = next((c for c in cases if c['case_id']=='FULL_DEP'), None)
        if full:
            cargo = [r for r in full['items'] if r.get('hold_id')]
            used = sum(r['loaded_volume_m3'] for r in cargo)
            mass = sum(r['mass_t'] for r in cargo)
            if mass:
                sections[6] += (f'<p>五舱满载出港装货 {mass:,.2f} t，平均积载因数 {used/mass:.3f} m³/t，'
                                f'占用 {used:,.2f} m³，剩余 {total-used:,.2f} m³。</p>')
    low, high = layout['hoist_speed_m_min']
    gaps = layout['machinery_gaps']
    roles = layout['berths_by_role']
    required = {'船长级':2,'高级船员':3,'中级船员':5,'初级船员':7,'普通船员':7,'领航员':1}
    sections[13] = (
        f'<h3>舱口与起货设备</h3><p>{len(layout["hatches"])} 套液压折叠式舱盖，配{escape(layout["hatch_lock"])}。'
        f'设 {len(layout["cranes"])} 台{escape(layout["crane_type"])}，起升速度 {low}～{high} m/min。'
        '工作半径按相邻两舱口最远角点核算。</p>'+
        table([{'吊机':r['id'].replace('CRANE_', '吊机 '),'安全工作负荷 / t':r['swl_t'],'幅度 / m':r['outreach_m'],
                '所需幅度 / m':r['required_outreach_m'],'余量 / m':r['outreach_margin_m'],
                '轴线至最近舱口边 / m':r['axis_to_hatch_m']} for r in layout['cranes']])+
        f'<h3>居住甲板与铺位</h3><p>共 {layout["berths"]} 个铺位，按单人间分配，房号按甲板连续编排。</p>'+
        table([{'等级':role,'甲板':'、'.join(r['deck'] for r in layout['berth_decks'] if r['role']==role),
                '要求':count,'布置':roles.get(role,0),'核对':'符合' if roles.get(role)==count else '有差异'}
               for role,count in required.items()])+
        '<h3>机舱设备与舾装要求</h3><p>按无人机舱配置。3 台同型主柴油发电机组可并车，柴油机适用 50 ℃ 下黏度为 380 cSt 的重油。'
        '应急机组布置于上层建筑独立处所，采用 MDO 燃料、立式四冲程单作用筒形活塞水冷柴油机，'
        '配独立冷却和滑油系统。柴油机与发电机同底座，采用弹性安装。</p>'
        '<p>设 1 台立式焊接烟管组合锅炉。正常航行利用主机废气产汽，燃油段与主机使用同种重油，冷启动使用柴油。'
        '必要时两段同时运行，紧急状态允许废气段干烧。按航区和船级要求配备锚泊、系泊、救生、消防、导航通信及防污染设备。</p>'+
        table([{'设备':m['name'],'编号':m['id'],'纵向起点 / m':m['x_m'][0],'纵向终点 / m':m['x_m'][1],
                '横向下限 / m':m['y_m'][0],'横向上限 / m':m['y_m'][1]} for m in layout['machinery']])+
        f'<p>机舱预留矩形共检查 {len(gaps)} 对，重叠 {sum(g["overlap"] for g in gaps)} 对。'
        f'最小平面边距为 {min(g["distance_m"] for g in gaps):.2f} m，未扣除设备拆装和检修空间。</p>')
    if 14 in data and data[14]['selected_engine']:
        power = data[14]
        engine, prop = power['selected_engine'], power['selected_propeller']
        shaft = power['assumptions']
        center = Point(0., shaft['center_z_m'])
        clearance = ctx.slicer().section(shaft['x_m']).distance(center)-prop['diameter_m']/2
        rudder = next(r for r in ctx.config['powering']['resistance']['appendages'] if r['name']=='舵')
        speeds = {r['condition']:r['speed_kn'] for r in power['operating_points'] if r['point']=='CSR'}
        sections[14] = (
            f'<h3>推进与操纵</h3><p>选用 1 台 MAN B&amp;W 系列 {escape(engine["model"])} 主机，SMCR {engine["smcr_kW"]:,.0f} kW，'
            f'CSR {engine["csr_kW"]:,.0f} kW。配 {escape(prop["id"])} 螺旋桨，直径 {prop["diameter_m"]:.2f} m。'
            f'伴流分数 {shaft["wake_fraction"]}、推力减额分数 {shaft["thrust_deduction"]} 为方案计算输入。</p>'
            f'<p>轴系的纵向坐标为 {shaft["x_m"]:.2f} m，桨盘外缘至该横剖面主船体的最小径向净距为 {clearance:.3f} m。'
            f'舵的附体阻力按湿表面积 {rudder["area_m2"]} m²、系数 {rudder["factor"]} 计算。'
            '</p>'
            '<h3>航速预报与试验项目</h3><p>设计吃水下按船底清洁、平静开阔深水、主机持续服务功率考核约 14 kn。'
            '表内航速为计算预报。</p>'+
            table([{'工况':label,'艏吃水 / m':power['conditions'][key]['forward_draft_m'],
                    '艉吃水 / m':power['conditions'][key]['aft_draft_m'],'CSR 预报 / kn':speeds.get(key),
                    '对应试验项目':'阻力、带桨自航'}
                   for key,label in [('DESIGN','设计'),('SCANTLING','结构'),('BALLAST','压载出港')]]))
        if power.get('endurance'):
            endurance = power['endurance']
            sections[14] += (f'<p>满载出港按 CSR 计算，续航力 {endurance["available_range_nm"]:,.1f} 海里，'
                             f'目标 {endurance["target_distance_nm"]:,.0f} 海里。</p>')
    if 15 in data:
        cost, eedi = data[15]['cost'], data[15]['eedi']
        steel = ctx.config['design_assessment']['cost']['steel_mass_t']
        sections[15] = (
            f'<h3>能效及建造概算</h3><p>EEDI 达到值 {eedi["attained_g_t_nm"]:.4f}，'
            f'第三阶段要求值 {eedi["required_g_t_nm"]:.4f} g CO₂/(t·n mile)，'
            f'相对限值偏差 {eedi["excess_percent"]:+.2f}%。EEDI 仅用于计算和比较，不参与设计校核、方案筛选或寻优排序。</p>'
            f'<p>价格基准年为 {cost["price_year"]} 年。采用{escape(cost["price_basis"])}。全船钢料预算取 {steel:,.2f} t，'
            f'模型统计的 {hull["structure_mass_t"]:,.2f} t 仅含船壳与主要隔板，不重复计价。</p>'
            f'<p>直接费用 {cost["direct_CNY"]/10000:,.2f} 万元，计入 {cost["contingency_fraction"]:.0%} 不可预见费后，'
            f'合计 {cost["total_CNY"]/10000:,.2f} 万元。{escape(cost["scope"])}</p>')
    if 15 in sections:
        sections[15] += ('<h3>附加设计依据</h3><p>主机据 Everllence Marine Engine Programme 2026 第二版第 33 页。'
                         '甲板起重机参照 MacGregor GL 系列，起升速度设计点取 19 m/min。'
                         '按相邻舱口最远角点确定幅度，系列参数仅用于初选，吊重曲线与开盖净空需由具体型号确定。</p>'
                         '<p>主发电机按可燃重油选型，航行预算采用柴油。机舱平面矩形用于检查静态占地，桨盘距离为径向值。'
                         '设计、结构及压载工况均采用计算预报。课程不作试验修正。</p>')
    return sections
