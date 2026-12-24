"""完整稳性校核采用 2008 IS Code 第 2.2 节和第 2.3 节。"""
import math
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq

from fsgy_surf.io.files import save_json, write_csv
from windage import build_profile, projected_windage, tabulated_windage
from intact_report import write_report, weather_rows, rule_result, SIDE, STATUS


THRESHOLDS = dict(AREA30=.055, AREA40=.09, AREA3040=.03, GZ=.2, GM=.15, MAXGZ=25.)
LABELS = dict(AREA30='0° 至 30° 的 GZ 面积', AREA40='0° 至 40° 或进水角的 GZ 面积',
              AREA3040='30° 至 40° 或进水角的 GZ 面积', GZ='30° 及以上最大 GZ',
              GM='修正后的初稳性高度', MAXGZ='最大 GZ 对应角度')
UNITS = dict(AREA30='m·rad', AREA40='m·rad', AREA3040='m·rad', GZ='m', GM='m', MAXGZ='°')


def righting_curve(points):
    return PchipInterpolator(np.radians([p['angle_deg'] for p in points]),
                            [p['GZ_m'] for p in points], extrapolate=False)


def immersion_angles(points, xyz, lbp):
    """返回各采样点第一次没入自由纵倾水面的横倾角。"""
    angles = np.array([p['angle_deg'] for p in points])
    signed = np.radians([p['heel_signed_deg'] for p in points])
    level = np.array([p['plane_level_rotated_m'] for p in points])
    trim = np.array([p['rotated_trim_m'] for p in points])
    x, y, z = np.asarray(xyz).T
    margins = np.outer(np.cos(signed), z)-np.outer(np.sin(signed), y)
    margins -= level[:, None]+np.outer(trim/lbp, x-lbp/2)
    first = []
    for series in margins.T:
        if series[0] <= 0:
            first.append(0.)
            continue
        curve = PchipInterpolator(angles, series, extrapolate=False)
        # 形状保持插值只在采样点变号的区段内取过零点。
        roots = [float(root) for root in curve.roots(extrapolate=False) if 0 <= root <= angles[-1]]
        first.append(min(roots, default=None))
    return first, margins[0].tolist()


def flooding(points, openings, lbp):
    rows = []
    for opening in openings:
        xyz = opening.get('points_m')
        if xyz is None:
            xyz = [[opening[k] for k in ('x_m', 'y_m', 'z_m')]]
        if not np.isfinite(xyz).all():
            raise ValueError('进水开口坐标须为有限值。')
        angles, margins = immersion_angles(points, xyz, lbp)
        closure = opening.get('closure', 'open')
        if closure not in ('open', 'weathertight', 'no_progressive_flooding'):
            raise ValueError('进水开口 closure 须为 open、weathertight 或 no_progressive_flooding。')
        rows.append(dict(**opening, flooding_angle_deg=min((a for a in angles if a is not None), default=None),
                         margin_at_upright_m=min(margins), counts_as_downflooding=closure == 'open'))
    active = [r for r in rows if r['counts_as_downflooding'] and r['flooding_angle_deg'] is not None]
    first = min(active, key=lambda r:r['flooding_angle_deg']) if active else None
    return rows, first['flooding_angle_deg'] if first else None, first['id'] if first else None


def maximum(curve, lower, upper):
    candidates = [lower, upper] + [float(x) for x in curve.derivative().roots(extrapolate=False)
                                   if lower < x < upper]
    best = max(candidates, key=curve)
    return float(curve(best)), best


def basic_checks(curve, gm, kg, fa, thresholds, kg_scan, openings_known=True):
    limit = min(math.pi/2, math.radians(fa)) if fa is not None else math.pi/2
    a30, a40 = math.radians(30), math.radians(40)
    area_end = min(a40, limit)
    integral = curve.antiderivative()
    areas = [float(integral(min(a30, limit))-integral(0.)),
             float(integral(area_end)-integral(0.)),
             float(integral(area_end)-integral(a30)) if area_end > a30 else 0.]
    peak, peak_angle = maximum(curve, 0., limit)
    enough_heel = limit >= a30
    gz30 = maximum(curve, a30, limit)[0] if enough_heel else None
    values = dict(zip(('AREA30', 'AREA40', 'AREA3040'), areas))
    values.update(GZ=gz30, GM=gm, MAXGZ=math.degrees(peak_angle))
    checks = []
    for key, value in values.items():
        met = value is not None and value >= thresholds[key]
        if key in ('AREA30', 'AREA3040', 'GZ') and not enough_heel:
            met = False
        if not openings_known and key != 'GM':
            met = None
        checks.append(dict(criterion=key, name=LABELS[key], unit=UNITS[key], actual=value,
                           required=thresholds[key], met=met))
    limits = dict.fromkeys(values)
    limits['GM'] = kg+gm-thresholds['GM']
    if area_end > 0:
        limits['AREA40'] = kg+(areas[1]-thresholds['AREA40'])/(1-math.cos(area_end))
    if enough_heel:
        limits['AREA30'] = kg+(areas[0]-thresholds['AREA30'])/(1-math.cos(a30))
        high = np.linspace(a30, limit, max(2, int(math.degrees(limit-a30)*20)+1))
        limits['GZ'] = float(np.max(kg+(curve(high)-thresholds['GZ'])/np.sin(high)))
    if area_end > a30:
        limits['AREA3040'] = kg+(areas[2]-thresholds['AREA3040'])/(math.cos(a30)-math.cos(area_end))
    peak_min = math.radians(thresholds['MAXGZ'])
    if 0. < peak_min <= limit:
        angles = np.unique(np.r_[np.linspace(0., limit, 1801), peak_min])
        candidates = np.linspace(*kg_scan)
        change = (candidates[:, None]-kg)*np.sin(angles)
        shifted = curve(angles)-change
        high = angles >= peak_min
        permitted = candidates[shifted[:, high].max(axis=1) >= shifted[:, ~high].max(axis=1)]
        if len(permitted) and permitted[-1] < candidates[-1]:
            limits['MAXGZ'] = float(permitted[-1])
    status = 'fail' if any(c['met'] is False for c in checks) else 'pass' if openings_known else 'pending'
    finite = {k: v for k,v in limits.items() if v is not None}
    controlling = min(finite, key=finite.get) if openings_known and enough_heel else None
    return dict(area_0_30_mrad=areas[0], area_0_40_or_flooding_mrad=areas[1],
                area_30_40_or_flooding_mrad=areas[2], GZmax_m=peak,
                GZmax_angle_deg=math.degrees(peak_angle), GZ_from_30_m=gz30,
                GZ_valid_to_deg=math.degrees(limit), GM_m=gm, basic_checks=checks, basic_status=status,
                KG_limits_by_criterion=limits, KG_limit_controlling=controlling,
                KG_limit_basic_m=finite.get(controlling), KG_limit_model='冻结工况浮力曲线，仅计基本衡准')


def roll_data(beam, draft, kg, gm, lwl, cb, settings, case_id, side):
    bd = beam/draft
    ratio = (kg-draft)/draft
    period = 2*beam/math.sqrt(gm)*(.373+.023*bd-.043*lwl/100) if gm > 0 else None
    reasons = []
    if bd >= 3.5:
        reasons.append('B/d ≥ 3.5')
    if not -.3 <= ratio <= .5:
        reasons.append('(KG/d − 1) 超出 −0.3 至 0.5')
    if period is None or period >= 20.:
        reasons.append('横摇周期无有效值或 ≥ 20 s')
    result = dict(beam_draft_ratio=bd, kg_draft_minus_one=ratio, roll_period_s=period,
                  block_coefficient=cb, lwl_m=lwl, empirical_applicable=not reasons,
                  outside_empirical_range=reasons, roll_to_windward_deg=None, roll_method=None)
    substitute = settings.get('alternative_roll', {}).get(case_id, {})
    if side in substitute:
        substitute = substitute[side]
    if 'angle_deg' in substitute:
        angle = float(substitute['angle_deg'])
        if not 0 < angle <= 90 or not substitute.get('source'):
            raise ValueError('替代横摇角应在 0° 至 90° 之间并给出依据。')
        result.update(roll_to_windward_deg=angle, roll_method=substitute['source'])
    elif period is not None and period < 20 and .73+.6*ratio > 0:
        x1 = float(np.interp(bd, [2.4,2.5,2.6,2.7,2.8,2.9,3,3.1,3.2,3.3,3.4,3.5],
                                 [1,.98,.96,.95,.93,.91,.9,.88,.86,.84,.82,.8]))
        x2 = float(np.interp(cb, [.45,.5,.55,.6,.65,.7], [.75,.82,.89,.95,.97,1]))
        ak = float(settings['bilge_keel_area_m2'])
        k = float(np.interp(100*ak/(lwl*beam), [0,1,1.5,2,2.5,3,3.5,4],
                                              [1,.98,.95,.88,.79,.74,.72,.7]))
        s = float(np.interp(period, [6,7,8,12,14,16,18,20], [.1,.098,.093,.065,.053,.044,.038,.035]))
        r = .73+.6*ratio
        angle = 109*k*x1*x2*math.sqrt(r*s)
        if not reasons:
            result.update(x1=x1, x2=x2, k=k, r=r, s=s, roll_to_windward_deg=angle,
                          roll_method='MSC.267(85) §2.3.4')
        else:
            # 母型第 106、226 页均给出超范围工况的面积比。此处取表端系数，按课程衡准单独校核。
            result['trial_angle_deg'] = angle
    return result


def signed_curve(points, opposite):
    negative_angles = -np.radians([p['angle_deg'] for p in reversed(points[1:])])
    positive_angles = np.radians([p['angle_deg'] for p in points])
    if opposite is None:
        reverse = -np.array([p['GZ_m'] for p in reversed(points[1:])])
        reverse += 2*points[0]['GZ_m']*np.cos(negative_angles)
    else:
        negative_angles = -np.radians([p['angle_deg'] for p in reversed(opposite[1:])])
        reverse = [-p['GZ_m'] for p in reversed(opposite[1:])]
    return PchipInterpolator(np.r_[negative_angles, positive_angles],
                             np.r_[reverse, [p['GZ_m'] for p in points]], extrapolate=False)


def wind_checks(curve, zero_heel, mass, profile, roll, deck, flooding_angle, opposite_flooding,
                settings, reliable_openings):
    lw1 = float(settings.get('pressure_N_m2', 504.))*profile['moment_m3']/(1000*9.81*mass)
    lw2 = 1.5*lw1
    cap = math.radians(min(90., flooding_angle if flooding_angle is not None else 90.))
    roots = lambda lever, a,b: sorted(float(x) for x in curve.solve(lever, extrapolate=False) if a <= x <= b)
    derivative = curve.derivative()
    stable = [x for x in roots(lw1, zero_heel-1e-5, cap) if derivative(x) > 0]
    theta0 = stable[0] if stable else None
    allowed = min(16., .8*deck) if deck is not None else 16.
    steady_met = theta0 is not None and abs(math.degrees(theta0)) <= allowed
    all_gust = roots(lw2, theta0 if theta0 is not None else zero_heel, math.pi/2)
    gust_a = next((x for x in all_gust if derivative(x) > 0), None)
    gust_c = next((x for x in all_gust if gust_a is not None and x > gust_a and derivative(x) < 0), None)
    theta2 = min(math.radians(50.), cap, gust_c if gust_c is not None else math.pi/2)
    angle = roll['roll_to_windward_deg']
    theta_r = theta0-math.radians(angle) if theta0 is not None and angle is not None else None
    a = b = ratio = None
    maximum_roll = None
    dynamic_met = None
    windward_flood = False
    if theta0 is not None and gust_a is not None and gust_a < theta2:
        integral = curve.antiderivative()
        b = float(integral(theta2)-integral(gust_a)-lw2*(theta2-gust_a))

        def deficit(start):
            return float(lw2*(gust_a-start)-(integral(gust_a)-integral(start)))

        lower = max(curve.x[0], -math.radians(opposite_flooding) if opposite_flooding is not None else -math.pi/2)
        if lower < theta0 and deficit(theta0) <= b:
            end = brentq(lambda x: deficit(x)-b,lower,theta0) if deficit(lower) > b else lower
            maximum_roll = math.degrees(theta0-end)
        if theta_r is not None:
            windward_flood = opposite_flooding is not None and theta_r <= -math.radians(opposite_flooding)
            if lower <= theta_r < gust_a and not windward_flood:
                a = deficit(theta_r)
                if a > 0.:
                    ratio = b/a
    if angle is not None:
        dynamic_met = ratio is not None and ratio >= 1.
    if profile['extrapolated'] or not reliable_openings:
        steady_met = dynamic_met = None
        maximum_roll = None
    status = 'fail' if steady_met is False or dynamic_met is False else 'pass' if dynamic_met else 'pending'
    deg = lambda x: math.degrees(x) if x is not None else None
    return dict(**roll, lw1_m=lw1, lw2_m=lw2, steady_angle_deg=deg(theta0), steady_limit_deg=allowed,
                steady_angle_met=steady_met, gust_first_intersection_deg=deg(gust_a),
                gust_second_intersection_deg=deg(gust_c), integration_limit_deg=deg(theta2),
                windward_extreme_deg=deg(theta_r), windward_downflooding=windward_flood,
                area_a_mrad=a, area_b_mrad=b, ratio_b_a=ratio, ratio_met=dynamic_met,
                max_admissible_roll_deg=maximum_roll,
                status=status, profile=profile)


def overall(*statuses):
    return 'fail' if 'fail' in statuses else 'pending' if 'pending' in statuses else 'pass'


# 25°、30°、35°用于课程保守假设校核。其余角度保留原敏感性分析。
CONSERVATIVE = (25, 30, 35)
SENSITIVITY = (10, 20, 40, 50)


def weather_study(curve, calm, mass, profile, roll, deck, flood, opposite_flood, settings, openings_known):
    """同一工况只改变迎风横摇幅值，稳倾角、阵风力臂和开口边界保持一致。"""
    def evaluate(inputs):
        return wind_checks(curve, calm, mass, profile, inputs, deck, flood, opposite_flood,
                           settings, openings_known)

    official = evaluate(roll)
    official.setdefault('trial_angle_deg', None)
    official.update(trial_ratio=None, roll_sensitivity={})
    base = official
    method = '替代横摇角' if roll['roll_method'] else '缺少横摇角'
    if roll['roll_method'] == 'MSC.267(85) §2.3.4':
        method = '规范经验式'
    elif roll['roll_to_windward_deg'] is None and official['trial_angle_deg'] is not None:
        # 表外按端值取系数，保留原公式中的实际重心与吃水比。正式判定不采用试算角。
        base = evaluate(dict(roll, roll_to_windward_deg=official['trial_angle_deg']))
        official['trial_ratio'] = base['ratio_b_a']
        method = '范围外试算'

    def record(check, kind):
        keys = ('roll_to_windward_deg', 'windward_extreme_deg', 'area_a_mrad', 'area_b_mrad',
                'ratio_b_a', 'windward_downflooding', 'ratio_met', 'status')
        return dict(kind=kind, **{k:check[k] for k in keys})

    checks = [record(base, method)]
    for angle in CONSERVATIVE + SENSITIVITY:
        # 横摇角从稳态风倾位置量起，不能直接用负的假设角作为积分下限。
        check = evaluate(dict(roll, roll_to_windward_deg=angle))
        checks.append(record(check, '保守角校核' if angle in CONSERVATIVE else '敏感性分析'))
        official['roll_sensitivity'][str(angle)] = dict(
            ratio=check['ratio_b_a'], flooded=check['windward_downflooding'], status=check['status'])

    # 幅值增大时，面积 a 对横摇角（弧度）的导数为阵风力臂减迎风端 GZ。
    # 在端点和全部驻点核对其符号，确认 0～35° 内最不利的面积比出现在 35°。
    upper = max(CONSERVATIVE)
    bound = next(c for c in checks if c['kind']=='保守角校核' and c['roll_to_windward_deg']==upper)
    official.update(interval_status='pending', interval_limit_deg=upper, interval_margin_deg=None,
                    interval_min_ratio=None, interval_min_derivative_m=None)
    if official['max_admissible_roll_deg'] is not None:
        official['interval_margin_deg'] = official['max_admissible_roll_deg'] - upper
    if bound['status']=='fail':
        official['interval_status'] = 'fail'
    elif bound['status']=='pass':
        start = math.radians(bound['windward_extreme_deg'])
        stop = math.radians(official['steady_angle_deg'])
        extrema = curve.derivative().roots(extrapolate=False)
        angles = np.r_[start, extrema[(extrema>start) & (extrema<stop)], stop]
        slope = float(official['lw2_m'] - max(curve(angles)))
        official['interval_min_derivative_m'] = slope
        if slope >= 0 and official['interval_margin_deg'] is not None:
            official['interval_status'] = 'pass' if official['interval_margin_deg']>=0 else 'fail'
            official['interval_min_ratio'] = bound['ratio_b_a']
    # 图形在两段积分区间分别取样，面积数值取自分段三次曲线的原函数。
    diagram = []
    if base['area_a_mrad'] is not None and base['area_b_mrad'] is not None:
        limits = [base['windward_extreme_deg'], base['gust_first_intersection_deg'],
                  base['integration_limit_deg']]
        for left, right in zip(limits, limits[1:]):
            x = np.linspace(left, right, 101)
            diagram.append(list(zip(x.tolist(), curve(np.radians(x)).tolist())))
    return official, checks, diagram


def run(ctx):
    config = ctx.config['criteria']
    dimensions = ctx.data[3]['dimensions']
    lbp, beam = dimensions['lbp_m'], dimensions['beam_m']
    deck = ctx.geometry()['deck_edge']
    deck = np.vstack((deck, deck*[1.,-1.,1.]))
    openings = config.get('openings', [])
    openings_known = config.get('opening_inventory_complete', bool(openings))
    thresholds = dict(THRESHOLDS, **config.get('thresholds', {}))
    if any(not np.isfinite(v) or v < 0 for v in thresholds.values()):
        raise ValueError('criteria.thresholds 须为有限非负值。')
    left, right, count = config.get('kg_scan_m', [-5., 35., 801])
    if not np.isfinite([left,right]).all() or left >= right or type(count) is not int or count < 2:
        raise ValueError('criteria.kg_scan_m 需要 [下限、上限、样本点数]。')
    grouped, checked = {}, []
    for case in ctx.data[9]['cases']:
        points = [p for p in case['points'] if p['angle_deg'] <= 90.]
        if case['points'][-1]['angle_deg'] < 90. or len(points) < 3:
            raise ValueError('完整稳性需要至少三个横倾角及 90° 采样点。')
        if points[-1]['angle_deg'] < 90.:
            raise ValueError('开启完整稳性时，stability.angles_deg 需要包含 90°。')
        side = case['side']
        local_deck = deck[deck[:, 1] >= 0.] if side == 'PS' else deck[deck[:, 1] <= 0.]
        deck_angles, _ = immersion_angles(points, local_deck, lbp)
        deck_angle = min((a for a in deck_angles if a is not None), default=None)
        opening_rows, fa, first = flooding(points, openings, lbp)
        curve = righting_curve(points)
        gm, kg = case['summary']['GM_from_GZ_slope_m'], case['load']['KG_m']
        basic = basic_checks(curve, gm, kg, fa, thresholds, (left,right,count), openings_known)
        row = dict(case_id=case['case_id'], description=case['description'], curve_id=case['curve_id'],
                   side=side, **basic, openings=opening_rows, flooding_angle_deg=fa, first_opening=first,
                   deck_edge_immersion_deg=deck_angle, KG_m=kg, FSM_tm=case['load']['FSM_tm'],
                   FSM_loading_tm=case['load'].get('FSM_loading_tm',case['load']['FSM_tm']),
                   FSM_operational_additions_tm=case['load'].get('FSM_operational_additions_tm',{}),
                   KG_correction_m=case['load']['FSM_tm']/case['load']['mass_t'])
        grouped.setdefault(case['case_id'], {})[side] = (row,points,case['load'])
        checked.append(row)
    settings = config.get('weather')
    projection = build_profile(ctx, settings) if settings and 'wind_profile' not in settings else None
    equilibrium = {c['case_id']: c for c in ctx.data[8]['cases']}
    summaries = []
    for case_id, sides in grouped.items():
        eq = equilibrium[case_id]['calculated']
        draft, trim = eq['T_m'], eq['trim_m']
        if settings:
            profile = (projected_windage(projection,draft,trim,lbp) if projection is not None
                       else tabulated_windage(draft,settings['wind_profile']))
            if 'lwl_m' in settings:
                lwl = float(settings['lwl_m'])
            else:
                hydro = ctx.hydro().evaluate(draft,trim)
                lwl = hydro['waterline_forward_m']-hydro['waterline_aft_m']
            rho = ctx.config['environment']['water_density_t_m3']
            cb = eq['DISP_t']/(rho*lwl*beam*draft)
        for side, (row,points,load) in sides.items():
            row['wind'] = None
            row['weather_checks'] = []
            if settings:
                other = sides.get('SB' if side == 'PS' else 'PS')
                curve = signed_curve(points, other[1] if other else None)
                derivative = curve.derivative()
                calm = min((x for x in curve.roots(extrapolate=False)
                            if abs(x) < math.radians(10.) and derivative(x) > 0), key=abs, default=0.)
                roll = roll_data(beam,draft,row['KG_m'],row['GM_m'],lwl,cb,settings,case_id,side)
                row['wind'], row['weather_checks'], row['area_diagram'] = weather_study(
                    curve, calm, load['mass_t'], profile, roll, row['deck_edge_immersion_deg'],
                    row['flooding_angle_deg'], other[0]['flooding_angle_deg'] if other else None,
                    settings, openings_known)
                row['wind']['opposite_side_estimated'] = other is None
            row['weather_status'] = row['wind']['status'] if row['wind'] else 'pending'
            row['status'] = overall(row['basic_status'],row['weather_status'])
        rows = [r[0] for r in sides.values()]
        limits = [r for r in rows if r['KG_limit_basic_m'] is not None]
        control = min(limits, key=lambda r:r['KG_limit_basic_m']) if limits else None
        flood = [r for r in rows if r['flooding_angle_deg'] is not None]
        first = min(flood,key=lambda r:r['flooding_angle_deg']) if flood else None
        basic = overall(*(r['basic_status'] for r in rows))
        wind = overall(*(r['weather_status'] for r in rows))
        summaries.append(dict(case_id=case_id, description=rows[0]['description'], draft_m=draft, trim_m=trim,
            forward_draft_m=eq['TF_m'], aft_draft_m=eq['TA_m'], displacement_t=eq['DISP_t'],
            GM_m=min(r['GM_m'] for r in rows), KG_m=rows[0]['KG_m'], FSM_tm=rows[0]['FSM_tm'],
            flooding_angle_deg=first['flooding_angle_deg'] if first else None,
            first_opening=first['first_opening'] if first else None,
            KG_limit_basic_m=control['KG_limit_basic_m'] if control else None,
            KG_limit_side=control['side'] if control else None,
            KG_limit_controlling=control['KG_limit_controlling'] if control else None,
            basic_status=basic, weather_status=wind, status=overall(basic,wind)))
        if settings:
            summary = summaries[-1]
            summary['weather_calculated'] = overall(*(r['weather_checks'][0]['status'] for r in rows))
            summary['conservative_status'] = overall(*(test['status'] for r in rows
                for test in r['weather_checks'] if test['kind']=='保守角校核'))
            summary['weather_method'] = '、'.join(dict.fromkeys(r['weather_checks'][0]['kind'] for r in rows))
            summary['interval_status'] = overall(*(r['wind']['interval_status'] for r in rows))
            summary['course_weather_status'] = overall(summary['weather_calculated'],
                summary['conservative_status'], summary['interval_status'])
            summary['course_stability_status'] = overall(basic, summary['course_weather_status'])
            summary['weather_basis'] = '；'.join(dict.fromkeys(
                '、'.join(r['wind']['outside_empirical_range'])+'，缺少认可横摇角'
                if r['wind']['roll_to_windward_deg'] is None and r['wind']['outside_empirical_range']
                else r['wind']['roll_method'] or '无可用横摇角' for r in rows))
    out = ctx.output(10)
    if settings:
        write_csv(out/'风浪衡准逐舷校核.csv', weather_rows(checked))
    write_csv(out/'criteria.csv',[dict(r, 基本衡准=STATUS[r['basic_status']], 风浪规范判定=rule_result(r),
        规范依据及限制=r.get('weather_basis','未配置风压参数'), 课程风浪校核=STATUS[r.get('course_weather_status','pending')],
        课程稳性综合=STATUS[r.get('course_stability_status','pending')],
        风浪计算结果=STATUS[r.get('weather_calculated','pending')], 保守角校核=STATUS[r.get('conservative_status','pending')])
        for r in summaries])
    write_csv(out/'basic_checks.csv',[dict(case_id=r['case_id'],description=r['description'],side=r['side'],舷侧=SIDE[r['side']],**c)
                                      for r in checked for c in r['basic_checks']])
    write_csv(out/'openings.csv',[dict(case_id=r['case_id'],description=r['description'],side=r['side'],舷侧=SIDE[r['side']],**o)
                                  for r in checked for o in r['openings']])
    write_csv(out/'weather.csv',[dict(case_id=r['case_id'],description=r['description'],side=r['side'],舷侧=SIDE[r['side']],**r['wind'])
                                 for r in checked if r['wind'] is not None])
    result = dict(cases=checked,summary=summaries, opening_basis=config.get('opening_basis',''),
                  windage_basis=(settings or {}).get('profile_basis',''),
                  model_scope=ctx.data[9]['model_scope'], stability_scope='海水完整稳性，按指定装载工况')
    result['report_file'] = str(write_report(ctx, result))
    save_json(out/'criteria.json',result)
    return result
