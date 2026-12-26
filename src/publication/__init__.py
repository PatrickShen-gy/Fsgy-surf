"""将同一次计算的表格、模型与图纸整理为课程成果。"""
from pathlib import Path
import csv
import json
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from lxml import html
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

TITLES = {2:'技术规格书', 3:'总布置图', 4:'型线图', 5:'舱容图', 6:'静水力计算书',
          7:'舱容计算书', 8:'稳性计算书', 9:'快速性计算书'}
BREAK = '\n\\clearpage\n'


def esc(value):
    text = str(value).replace('−','-').replace('₂','$_2$').replace('★',r'$\star$')
    for char in '%#&_':
        text = text.replace(char, '\\'+char)
    for char, symbol in zip('Δ∇≥≤×', ('Delta','nabla','ge','le','times')):
        text = text.replace(char, '$\\'+symbol+'$')
    return text


def title(label):
    return '\n\\section*{'+esc(label)+'}\n'


def num(value):
    try:
        return f'{float(value):.3f}'
    except (ValueError, TypeError):
        return value or '—'


def table(labels, rows, widths=None):
    heads = labels.split('|')
    if widths:
        cols = ''.join(r'>{\raggedright\arraybackslash}p{'+str(w)+'mm}' for w in widths)
    else:
        cols = 'l'+'r'*(len(heads)-1)
    def line(values):
        return ' & '.join(esc(v) for v in values)+r' \\'+'\n'
    return ('\n{\\small\\begin{longtable}{'+cols+'}\n\\toprule\n'+line(heads)
            +'\\midrule\\endhead\n'+''.join(line(row) for row in rows)
            +'\\bottomrule\\end{longtable}}\n')


def fields(head, data, keys):
    return table(head, [[num(r[k]) for k in keys.split()] for r in data])


def graph(folder, name, curves, xlabel, ylabel):
    fig, ax = plt.subplots(figsize=(6,2.6), layout='constrained')
    for (label, x, y), style in zip(curves, ['-','--','-.',':']):
        ax.plot(x, y, style, lw=1.5, label=label)
    ax.set(xlabel=xlabel, ylabel=ylabel)
    ax.grid(alpha=.25)
    ax.legend(fontsize=8)
    fig.savefig(folder/(name+'.pdf'))
    plt.close(fig)
    return '\n\\par\\noindent\\includegraphics[width=\\linewidth]{'+name+'.pdf}\\par\n'


def series(label, data, x, y):
    return label, [float(r[x]) for r in data], [float(r[y]) for r in data]


def chapters(root, folder):
    def find(name):
        return next(root.glob('*/'+name))
    def rows(name):
        with find(name+'.csv').open(encoding='utf-8-sig') as f:
            return list(csv.DictReader(f))
    def data(name):
        return json.loads(find(name+'.json').read_text(encoding='utf8'))
    dims = data('geometry')['dimensions']
    ship = f"散货船　$L_{{pp}}$ = {dims['lbp_m']:g} m　$B$ = {dims['beam_m']:g} m　$D$ = {dims['depth_m']:g} m"
    cap = [r for r in rows('capacities') if r['loadable']=='True']
    spec = html.fromstring(find('technical_specification.html').read_text(encoding='utf8'))
    body = ''
    extra = ''
    for e in spec.xpath('//h3 | //p[preceding::h3] | //table'):
        if e.text_content()=='本页内容':
            continue
        if e.tag=='h3':
            appendix = e.text_content() in ['球鼻艏拟合与过渡','能效及建造概算','附加设计依据']
            part = title(e.text_content())
        elif e.tag=='p':
            part = esc(e.text_content())+'\n\n'
        else:
            cells = [[c.text_content().strip() for c in r.xpath('./th|./td')] for r in e.xpath('.//tr')]
            if not cells:
                continue
            n = len(cells[0])
            part = table('|'.join(cells[0]),cells[1:],[int(155/n-2.3)]*n)
        if appendix:
            extra += part
        else:
            body += part
    layout = data('arrangement')
    body += title('舱口位置与尺度')+table('货舱|艉端 x / m|艏端 x / m|净宽 / m|围板高 / m',
        [[h['id'],*map(num,h['x_m']),num(h['y_m'][1]-h['y_m'][0]),num(h['coaming_m'])] for h in layout['hatches']])
    body += BREAK+title('附录　设计依据与布置明细')+extra
    if layout.get('rooms'):
        body += title('居住舱室分配')+table('房号|甲板|等级|铺位数',
            [[r['id'],r['deck'],r['role'],r['count']] for r in layout['rooms']])
    yield 2, ship, body

    hydro = rows('hydrostatics')
    h = [r for r in hydro if float(r['trim_m'])==0]
    body = title('计算条件与主要吃水')
    rho = float(h[0]['displacement_moulded_t'])/float(h[0]['VOLM'])
    body += f'海水密度 {rho:.4f} t/m³。原点取艉垂线、中线面和基线交点，向艏、左舷和上方为正。平浮时按水面裁切封闭三角网格，以浸没部分求体积与浮心。'
    body += r"""
\[
 \Delta_m=\rho\nabla,\quad C_B=\frac{\nabla}{L_{pp}Bd},\quad
 BM_T=\frac{I_T}{\nabla},\quad KM_T=KB+BM_T
\]
水线面惯性矩通过漂心取轴。每厘米吃水吨数和每厘米纵倾力矩按下式近似计算。
\[
 TPC=\rho A_w/100,\qquad MCT=\rho I_L/(100L_{pp})
\]
"""
    body += table('参数|单位|采用值',[[r['label'],r['unit'],num(r['adopted_value'])] for r in rows('principal_particulars')])
    body += BREAK+title('平浮静水力表')+'吃水和浮心坐标用 m，体积用 m³，排水量用 t，水线面和湿表面积用 m²。'
    body += fields('d|型体积|排水量|水线面|湿表面|LCB|KB|漂心 x', h,'draft_m VOLM DISP WLA WSA LCB VCB LCA')
    body += BREAK+title('稳心与船型系数')+'稳心高度用 m，TPC 用 t/cm，MCT 用 t·m/cm。各系数按垂线间长口径。'
    body += fields('d|KMT|KML|TPC|MCT|Cb|Cp|Cm|Cw',h,'draft_m KMT KML TCP MCT CB CP CM CW')
    for i,(ks,unit) in enumerate([(['DISP'],'t'),(['LCB','LCA'],'m'),(['KMT','VCB','BMT_m'],'m'),(['CB','CP','CW'],'-')]):
        if i%2==0:
            body += BREAK+title('静水力曲线' if not i else '横稳心与船型系数曲线')
        body += graph(folder,'hydro'+str(i),[series(k,h,'draft_m',k) for k in ks],'Draft (m)',unit)
    body += BREAK+title('附录　邦戎曲线与积分口径')
    body += '横剖面积按各站封闭轮廓与水面以下半平面的交集计算。相邻站距按实际坐标取值。静水力表中 TCP 字段表示 TPC。'
    bon = rows('bonjean')
    xs = sorted({r['x_m'] for r in bon},key=float)
    stations = [min(xs,key=lambda x:abs(float(x)-dims['lbp_m']*k/20)) for k in (2,5,10,15,17,19,19.5,20)]
    for i, group in enumerate((stations[:4],stations[4:])):
        curves = [series('x='+x, [r for r in bon if abs(float(r['x_m'])-float(x))<0.0001],'draft_m','area_m2') for x in group]
        if all(c[1] for c in curves):
            body += graph(folder, 'bon'+str(i), curves,'Draft (m)','Area (m²)')
    yield 6, ship, body

    body = title('舱容与装载')+'按三维舱界计算毛容积，乘净容积系数后得到可用容积。液体质量另乘实际装载率和密度。舱界及重心坐标用 m，容积用 m³。'
    totals = {}
    for r in cap:
        t = totals.setdefault(r['purpose'],[0,0])
        t[0] += float(r['volume_m3'])
        t[1] += float(r['net_volume_m3'])
    body += table('用途|毛容积|扣除量|净容积',[[k,num(a),num(a-b),num(b)] for k,(a,b) in totals.items()])
    body += title('货物分配')+'货量用 t，积载因数用 m³/t。出港与到港采用同一货物分配。'
    body += fields('工况|货舱|货量|积载因数|所需容积|余量',[r for r in rows('cargo_capacity') if r['case_id'].endswith('DEP')],
                   'case_id hold_id cargo_mass_t stowage_factor_m3_t required_volume_m3 volume_margin_m3')
    body += BREAK+title('货舱肋位与纵向布置')
    body += '母型肋号用于定位，改型后各舱起止位置按距艉垂线的米数控制。横舱壁两面各按半板厚退让。'
    frames = [208,177,141,105,69,34]
    body += table('舱号|母型肋位|艉界 m|艏界 m|舱长 m',
                  [[q['id'], f'FR{frames[i+1]}–{frames[i]}', num(q['start_m']),num(q['end_m']),
                    num(float(q['end_m'])-float(q['start_m']))] for i,q in enumerate(sorted(
                    [a for a in cap if a['category']=='cargo'],key=lambda a:a['id']))])
    levels = rows('level_curves')
    for ident in ('HOLD_1','FOT_4_P'):
        part = [r for r in levels if r['geometry_id']==ident]
        if part:
            body += graph(folder,'level'+ident.replace('_',''),
                          [series(ident,part,'level_BL_m','net_volume_m3')],'Level above BL (m)','Net volume (m³)')
    for i in range(0,len(cap),22):
        group=cap[i:i+22]
        body += BREAK+title('逐舱界限、容积及重心')+'P 表示左舷，S 表示右舷。WBT 为边压载舱，DB 为双层底舱。'
        body += fields('舱号|艉界|艏界|毛容积|系数|净容积|x|y|z',group,'id start_m end_m volume_m3 net_volume_ratio net_volume_m3 CGX_m CGY_m CGZ_m')
    body += BREAK+title('附录　分舱装载表')+'液面取距基线高度。自由液面惯性矩按液面形心纵轴计算，单位为 m⁴。空舱无装载重心。'
    body += fields('舱号|装载率|液面|净容积|x|y|z|惯性矩',
                   [r for r in rows('filling_curves') if r['geometry_id'] in {c['id'] for c in cap}],
                   'geometry_id fill_fraction level_BL_m net_volume_m3 CGX_m CGY_m CGZ_m free_surface_IT_m4')
    yield 7, ship, body

    check = rows('criteria')
    gz = rows('gz_curves')
    items = rows('items')
    tests = rows('basic_checks')
    weather = rows('风浪衡准逐舷校核')
    body = title('完整稳性校核汇总')
    body += '按各工况分项重量及三向力矩求重心。每一横倾角求解排水量与纵向力矩平衡，按实际浮心计算复原力臂。'
    body += r"""
\[
 GM_c=KM-KG-\frac{\sum FSM}{\Delta},\qquad
 GZ_c=GZ_0-\frac{\sum FSM}{\Delta}\sin\varphi
\]
"""
    body += '基本衡准按 2008 IS Code A/2.2。风浪校核按 A/2.3 的稳倾角与面积比要求，课程另查 25°、30°、35° 和连续区间。'
    body += table('工况|排水量 t|GM m|进水角 °|基本|风浪|课程综合',
                  [[r['case_id'],num(r['displacement_t']),num(r['GM_m']),num(r['flooding_angle_deg']),
                    r['基本衡准'],r['课程风浪校核'],r['课程稳性综合']] for r in check])
    body += title('平衡浮态')+'长度用 m，纵倾取艏吃水减艉吃水。FSM 用 t·m，计入消耗品舱组的最不利自由液面。'
    body += fields('工况|艏吃水|艉吃水|纵倾|KG|FSM|限制开口',check,
                   'case_id forward_draft_m aft_draft_m trim_m KG_m FSM_tm first_opening')
    body += BREAK+title('重量与重心')+fields('工况|载重 t|货量 t|LCG m|TCG m|KG m',rows('weights'),
                                       'case_id deadweight_t cargo_t LCG_m TCG_m KG_m')
    body += title('自由液面与初稳性')
    body += '实配液体按液面横向惯性矩与密度之积求和。消耗品按规定的舱对比较最不利力矩，仅补计超过实配值的差额。下表分别列实际装载和稳性校核的自由液面力矩，单位 t·m。'
    actual = {r['case_id']:r for r in rows('weights')}
    body += table('工况|实配|校核|追加|校核修正 m|基本 KG 上限 m',
                  [[r['case_id'], num(actual[r['case_id']]['FSM_tm']),num(r['FSM_tm']),
                    num(float(r['FSM_tm'])-float(actual[r['case_id']]['FSM_tm'])),
                    num(float(r['FSM_tm'])/float(r['displacement_t'])),num(r['KG_limit_basic_m'])] for r in check])
    body += title('进水开口')
    body += fields('编号|x m|y m|z m|关闭条件', [q for q in rows('openings') if q['side']=='PS' and q['case_id']==check[0]['case_id']],
                   'id x_m y_m z_m closure')
    for i,r in enumerate(check):
        key=r['case_id']
        body += BREAK+title(r['description'])
        curves = [series(side,[q for q in gz if q['case_id']==key and q['side']==side and float(q['angle_deg'])<=80],
                         'angle_deg','GZ_m') for side in ('PS','SB')]
        body += graph(folder,'gz'+str(i),curves,'Heel (deg)','GZ (m)')
        body += 'PS 为左舷，SB 为右舷。衡准面积按弧度积分，40° 区间终点取 40° 与进水角较小值。'
        sub = [q for q in tests if q['case_id']==key]
        body += table('衡准|单位|下限|左舷|右舷|结论',
                      [[a['name'],a['unit'],num(a['required']),num(a['actual']),num(b['actual']),
                        '通过' if a['met']==b['met']=='True' else '未通过']
                       for a in sub if a['side']=='PS' for b in sub if b['side']=='SB' and a['criterion']==b['criterion']])
        body += title('风浪面积比校核')
        w = [q for q in weather if q['工况编号']==key and q['计算方式']!='敏感性分析']
        body += table('舷侧|横摇角°|稳倾角°|限值°|a|b|b/a|校核',
                      [[num(q[k]) for k in ('舷侧','横摇角 / °','稳倾角 / °','稳倾限值 / °','面积 a / m·rad','面积 b / m·rad','面积比 b/a','该角度校核')] for q in w])
    body += BREAK+title('附录 A　横摇角与母型对照')
    body += 'MSC.267(85) A/2.3.4 的经验公式为'
    body += r'\[ \phi_1=109\,kX_1X_2\sqrt{rs},\quad r=0.73+0.6(KG/d-1). \]'
    body += '第 2.3.5 条列明数据范围为 B/d 小于 3.5，KG/d−1 在 −0.3 至 0.5 之间，横摇周期小于 20 s。'
    body += '母型装载手册第 29 页列出公式。第 106 页压载吃水 5.971 m，B/d 为 4.82，IMOWEATH 为 3.449。第 226 页吃水 10.078 m、KG 为 6.15 m，相对重心比为 −0.390，IMOWEATH 为 3.063。两页均判为 OK，未列具体横摇角的选取过程。\n\n'
    body += '压载工况卸货后吃水变浅，船宽不变，导致宽吃水比偏大。隔舱重货密度大，货物集中在内底附近，使重心相对水面偏低。到港油水消耗和补压载进一步改变两项比值。'
    body += table('工况|B/d|KG/d−1|周期 s|基准角 °|范围',
                  [[w['case_id'],num(w['beam_draft_ratio']),num(w['kg_draft_minus_one']),num(w['roll_period_s']),
                    num(w['roll_to_windward_deg'] or w['trial_angle_deg']), '范围内' if w['empirical_applicable']=='True' else '范围外']
                   for w in rows('weather') if w['side']=='PS'])
    body += '本设计对范围外工况按表端系数和实际相对重心计算课程基准角。两舷均校核稳倾、进水及面积比。正文给出课程结论，规则适用性记录在原始衡准表中。'
    body += BREAK+title('连续区间最小面积比')+fields('工况|舷侧|最小 b/a|临界角 °|角度余量 °',rows('weather'),
        'case_id side interval_min_ratio max_admissible_roll_deg interval_margin_deg')
    body += title('共用空船重量分布')
    body += fields('项目|质量 t|x m|y m|z m', [q for q in items if q['case_id']==check[0]['case_id'] and q['category']=='Lightweight'],
                   'id mass_t LCG_m TCG_m KG_m')
    for r in check:
        body += BREAK+title('附录 B　'+r['description']+'重量表')
        body += '空船分项见前表，下列为各项载重量，实配自由液面力矩单位为 t·m。'
        body += fields('项目|质量 t|x m|y m|z m|实配 FSM', [q for q in items if q['case_id']==r['case_id'] and q['category']!='Lightweight'],
                       'id mass_t LCG_m TCG_m KG_m FSM_tm')
    yield 8, ship, body

    perf = data('performance')
    eng, prop, shaft, voyage = [perf[k] for k in ('selected_engine','selected_propeller','assumptions','endurance')]
    points = rows('operating_points')
    power = rows('power_curves')
    body = title('静水阻力与功率')
    body += '采用 Holtrop–Mennen 1982 低速公式。依据实际水线长度、排水体积和湿表面积计算摩擦、黏性、兴波、球艏、附体、艉板和相关修正。速度换算取 1 kn = 1852/3600 m/s。'
    body += r"""
\[
 C_F=\frac{0.075}{(\log_{10}Re-2)^2},\quad R_F=\tfrac12\rho V^2SC_F,\quad P_E=R_T V
\]
"""
    body += '下表长度用 m，体积用 m³，面积用 m²。方形系数以实际水线长计算。'
    body += fields('工况|吃水|水线长|型体积|湿面积|Cb|Cp',rows('hull_inputs'),
                   'condition draft_m waterline_length_m volume_m3 wetted_area_m2 cb cp')
    body += title('设计吃水阻力分项（kN）')
    body += fields('kn|黏性|附体|兴波|球艏|艉板|修正|合计',
                   [r for r in power if r['condition']=='DESIGN' and 13<=float(r['speed_kn'])<=15],
                   'speed_kn viscous_kN appendage_kN wave_kN bulb_kN transom_kN correlation_kN total_resistance_kN')
    body += title('主机与螺旋桨')
    body += esc(f"选用 {eng['model']}，额定功率 {eng['smcr_kW']} kW，转速 {eng['smcr_rpm']:.2f} r/min。持续服务功率 {eng['csr_kW']:.0f} kW。螺旋桨 {prop['id']}，直径 {prop['diameter_m']:.2f} m。伴流分数 {shaft['wake_fraction']}，推力减额 {shaft['thrust_deduction']}，轴系效率 {shaft['shaft_efficiency']}。")
    body += r'\[ J=\frac{(1-w)V}{nD},\quad K_T\rho n^2D^4=\frac{R_T}{1-t},\quad P_B=\frac{2\pi\rho n^3D^5K_Q}{\eta_R\eta_S} \]'
    body += BREAK+title('阻力与功率曲线')
    for key,label in [('total_resistance_kN','Resistance (kN)'),('brake_power_kW','Brake power (kW)')]:
        body += graph(folder,key,[series(k,[r for r in power if r['condition']==k],'speed_kn',key) for k in perf['conditions']],'Speed (kn)',label)
    body += 'DESIGN 为设计吃水，SCANTLING 为结构吃水，BALLAST 为压载出港，VOYAGE 为满载出港。'
    body += fields('工况|工作点|kn|r/min|有效 kW|制动 kW|总效率',points,
                   'condition point speed_kn propeller_rpm effective_power_kW brake_power_kW overall_efficiency')
    body += BREAK+title('航速与燃油平衡')
    speed = next(q for q in points if q['condition']=='DESIGN' and q['point']=='CSR')
    body += esc(f"按清洁船底、平静开阔深水条件，反求设计吃水 CSR 航速 {float(speed['speed_kn']):.3f} kn，目标约 {perf['target_speed_kn']:g} kn。满载出港按 {voyage['voyage_speed_kn']:.3f} kn 航行 {voyage['target_distance_nm']:g} 海里，需 {voyage['voyage_duration_h']:.2f} h。")
    body += esc(f"主机比耗 {voyage['main_sfoc_g_kWh']:.1f} g/kWh，辅机负荷 {voyage['auxiliary_brake_power_kW']:.2f} kW，比耗 {voyage['auxiliary_sfoc_g_kWh']:g} g/kWh。航行消耗加 {voyage['consumption_margin_fraction']:.0%} 储备并保留到港存量。下表单位为 t。")
    body += fields('油种|消耗|储备|留存|需带|实带|余量',rows('fuel_balance'),
                   'fuel nominal_consumption_t voyage_allowance_t arrival_reserve_t required_departure_t planned_departure_t loading_margin_t')
    body += f"可用续航力 {voyage['available_range_nm']:.1f} 海里，"+('通过。' if voyage['meets_target'] else '未通过。')
    body += title('有效功率曲线')+graph(folder,'effective',[series(k,[r for r in power if r['condition']==k],'speed_kn','effective_power_kW') for k in perf['conditions']],'Speed (kn)','Effective power (kW)')
    body += BREAK+title('附录　推进参数和燃油舱')
    body += esc(eng['source'])+'。主机比耗按负荷线性插值。辅机使用柴油，海上由废气锅炉供汽，未另计补燃。桨盘间距按所在横剖面检查。'
    body += fields('工况|J|KT|KQ|推力 kN|扭矩 kN·m|桨尖浸深 m',[r for r in points if r['point']=='CSR'],
                   'condition j kt kq thrust_kN shaft_torque_kN_m tip_immersion_m')
    body += title('主机选型与航程复核')
    body += esc(f"选机点允许功率为 {eng['min_layout_kW']:.1f}～{eng['max_layout_kW']:.1f} kW。"
                f"在候选桨谱内求解推力平衡，按持续服务功率比例反推额定功率，检查主机转速及盘面比后选取可行组合。"
                f"燃油限制航程取各油种可航距离的最小值，控制油种为 {voyage['limiting_fuel']}。")
    body += title('燃油舱分配')
    body += fields('舱号|净容积 m³|密度|限装率|限装 t|出港 t|到港 t',rows('fuel_tanks'),
                   'tank_id net_volume_m3 density_t_m3 maximum_fill_fraction maximum_mass_t departure_mass_t arrival_reserve_t')
    yield 9, ship, body


def executable(name, pattern):
    found = os.environ.get(name.upper()) or shutil.which(name)
    if found:
        return found
    return next((str(p) for p in Path(pattern[0]).glob(pattern[1]) if p.is_file()), None)


def copy_drawings(root, out):
    """按交付编号复制第 13 阶段生成的同版 DXF 和 SVG。"""
    for i, name in [(3, 'general_arrangement'), (4, 'lines_plan'), (5, 'capacity_plan')]:
        source = next(root.glob('13*/' + name + '.dxf'))
        for suffix in ('.dxf', '.svg'):
            shutil.copyfile(source.with_suffix(suffix), out / f'{i:02d}_{TITLES[i]}{suffix}')


def export(root):
    root = Path(root).resolve()
    info = json.loads((root/'run.json').read_text(encoding='utf8'))
    if info.get('status')!='success' or not set(range(1,17)) <= {r['stage'] for r in info['stages']}:
        raise ValueError('须先完成全部 16 个阶段。')
    tex = executable('xelatex',(Path.home(), 'AppData/Local/Programs/MiKTeX/miktex/bin/x64/xelatex.exe'))
    cad = executable('accoreconsole',('E:/software/AutoCAD','AutoCAD */accoreconsole.exe'))
    if not tex:
        raise RuntimeError('未找到 XeLaTeX，请配置 XELATEX。')
    template = Path(__file__).with_name('ship.tex').read_text(encoding='utf-8-sig')
    target = root/'交付成果'
    with TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        out = work/'交付成果'
        out.mkdir()
        for index,ship,body in chapters(root, work):
            stem = 'book'+str(index)
            source = template.replace('@TITLE@',TITLES[index]).replace('@SHIP@',ship).replace('@BODY@',body)
            (work/(stem+'.tex')).write_text(source,encoding='utf8')
            for _ in range(2):
                command = [tex,'-interaction=nonstopmode','-halt-on-error','-no-shell-escape',stem+'.tex']
                if 'miktex' in tex.lower():
                    command.insert(1,'--disable-installer')
                process = subprocess.run(command,cwd=work,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=120)
                if process.returncode:
                    raise RuntimeError(process.stdout.decode('utf8','replace')[-1100:])
            print(index,[l for l in (work/(stem+'.log')).read_text(encoding='utf8',errors='replace').splitlines()
                         if 'Overfull' in l or 'Missing character' in l][:8])
            shutil.copyfile(work/(stem+'.pdf'),out/f'{index:02d}_{TITLES[index]}.pdf')
        copy_drawings(root, out)
        if cad:
            for i, source in enumerate(sorted(out.glob('*.dxf')), 1):
                shutil.copyfile(source,work/'drawing.dxf')
                script = work/'save.scr'
                script.write_text(f'_.FILEDIA\n0\n_.SAVEAS\n2018\nsheet{i}.dwg\n_.QUIT\n',encoding='ascii')
                dwg = work/f'sheet{i}.dwg'
                try:
                    subprocess.run([cad,'/i',str(work/'drawing.dxf'),'/s',str(script),'/l','en-US'],
                                   cwd=work,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    if dwg.exists() and dwg.read_bytes()[:6]==b'AC1032':
                        shutil.copyfile(dwg, source.with_suffix('.dwg'))
                    else:
                        print(f'{source.stem} 未生成 DWG，已保留 DXF 和 SVG。')
                except (OSError,subprocess.TimeoutExpired) as error:
                    print(f'AutoCAD 转换失败，已保留 DXF 和 SVG。{error}')
        target.mkdir(exist_ok=True)
        for f in out.iterdir():
            shutil.copyfile(f, target/f.name)
    print('交付成果',target)
