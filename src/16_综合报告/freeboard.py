"""课程 B 型散货船夏季干舷初算，适用船长 166～180 m。"""
from html import escape
import numpy as np
from shapely.geometry import box
from bonjean_calculation import MeshSlicer
from fsgy_surf.io.files import save_json, write_csv
from fsgy_surf.reporting.html import table


def freeboard_report(ctx, settings, out, review=None):
    dims = ctx.data[3]['dimensions']
    hydro = ctx.data[5]
    balance = hydro['principal_particulars']['deadweight_balance']
    draft = balance['summer_draft_m']
    if draft is None:
        return '<p>目标载重无可用平浮吃水，无法校核夏季干舷。</p>'
    result = freeboard_values(dims, draft, settings, ctx.hydro(), ctx.geometry(),
                              ctx.arrays(ctx.data[3]['upperworks_file']))
    if result is None:
        return '<p>船长超出当前 B 型干舷表范围（166～180 m），需扩展表 28.2。</p>'
    checks, inputs, corrections, sheer, ap = result
    length, beam = inputs['L / m'], dims['beam_m']
    limits = []
    for row in ctx.data.get(8,{}).get('loading_summary',[]):
        # 载重线位于船中，取两舷较深侧。艏艉吃水另与结构吃水比较。
        mid = row['aft_draft_m'] + row['trim_m']*(ap+length/2)/dims['lbp_m']
        mid += beam/2*abs(np.tan(np.deg2rad(row['heel_deg'])))
        margin = row['scantling_draft_margin_m']
        limits.append({'工况':row.get('description') or row['case_id'], '工况编号':row['case_id'],'船中较深舷 / m':mid,'拟定夏季线余量 / mm':1000*(draft-mid),
                       '结构吃水余量 / mm':1000*margin,'吃水初筛':'满足' if mid<=draft and margin>=0 else '超限'})
    result = dict(basis=settings['basis'],inputs=inputs,corrections=corrections,
                  sheer_mm=sheer.tolist(),checks=checks,conditions=limits)
    save_json(out/'freeboard.json', result)
    if review is not None:
        review.update(result)
    if limits:
        write_csv(out/'draft_checks.csv',limits)
    return ('<h3>夏季干舷及装载吃水初算</h3><p>'+escape(settings['basis'])+
            ' 按载重线公约第 28～39 条计算。设计吃水用于机桨匹配，拟定夏季吃水按目标载重平浮吃水选取。</p>'
            +table([inputs])+table([corrections])+table(checks)
            +('<p>拟定夏季线余量按载重线船长中点较深舷计算，结构吃水余量取艏艉较小值。'
              '干舷裕量用于检查载重线选取，不能直接用于增加装货量。</p>'+table(limits) if limits else ''))


def freeboard_values(dims, draft, settings, kernel, mesh, upper):
    depth, beam = dims['depth_m'], dims['beam_m']
    d1 = .85*depth
    point = kernel.evaluate(d1)
    fp = point['waterline_forward_m']
    length = max(.96*(fp-point['waterline_aft_m']), fp-settings['rudder_stock_x_m'])
    ap = fp-length
    if not 166 <= length <= 180:
        return None
    cb = point['VOLM']/(length*beam*d1)
    deck = mesh['deck_edge']
    fore, aft = upper['FORECASTLE_top_edge'], upper['POOP_DECK_top_edge']
    lf, la = fp-fore[:, 0].min(), aft[:, 0].max()-ap
    total = lf+la
    # 载重线公约表 28.2 及第 30、31、37、38 条。修正量单位为 mm。
    f0 = float(np.interp(length, np.arange(166,181),
                         [2640,2660,2680,2698,2716,2735,2754,2774,2795,2815,2835,2855,2875,2895,2915]))
    f2 = f0*max(0., (cb-.68)/1.36)
    edge = settings['stringer_mm']/1000
    f3 = 250*max(0., depth+edge-length/15)
    fraction = np.interp(total/length, np.linspace(0,1,11),
                         [0,.07,.14,.21,.31,.41,.52,.63,.753,.877,1])
    f4 = -1070*fraction if lf >= .07*length else 0.
    x = np.linspace(ap, fp, 7)
    sheer = 1000*(np.interp(x,deck[:,0],deck[:,2])-depth)
    standard = np.array([25,11.1,2.8,0,5.6,22.2,50])*(length/3+10)
    deficit = (standard-sheer) @ [1,3,3,2,3,3,1]/16
    f5 = max(0.,deficit)*(.75-total/(2*length))
    required = f0+f2+f3+f4+f5
    actual = 1000*(depth+edge-draft)
    # 第 39 条。按 0.85D 水线实切前半水线面，并积分艏部侧投影。
    wp = MeshSlicer(mesh['outer_vertices'][:,[2,0,1]], mesh['hydro_faces']).section(d1)
    area = wp.intersection(box(fp-length/2,-beam,fp,beam)).area
    cwf = area/(.5*length*beam)
    u = length/100
    bow_min = (6075*u-1875*u**2+200*u**3)*(2.08+.609*cb-1.603*cwf-.0129*length/d1)
    bow = 1000*(np.interp(fp,fore[:,0],fore[:,2])-draft)
    reserve_min = (.15*(f0+f2+f3)+4*(length/3+10))*length/1000
    reserve = 0.
    for line, start, end in [(deck,fp-.15*length,fp-lf),(fore,fp-lf,fp)]:
        xs = np.r_[start,line[(line[:,0]>start)&(line[:,0]<end),0],end]
        heights = np.interp(xs,line[:,0],line[:,2])-draft
        reserve += np.diff(xs) @ ((heights[:-1]+heights[1:])/2)
    checks = []
    for name, value, limit in [('夏季干舷 / mm',actual,required),('艏楼长度 / m',lf,.07*length),
                               ('艏高 / mm',bow,bow_min),('艏部储备浮力投影 / m²',reserve,reserve_min)]:
        checks.append({'项目':name,'实际':value,'要求':limit,'裕量':value-limit,
                       '初算':'满足' if value>=limit else '不足'})
    inputs = {'L / m':length,'0.85D / m':d1,'Cb':cb,'Cwf':cwf,'艏楼 / m':lf,'艉楼 / m':la,
              '设计吃水 / m':dims['design_draft_m'],'拟定夏季吃水 / m':draft,
              '结构吃水 / m':dims['scantling_draft_m'],'干舷对应吃水上限 / m':depth+edge-required/1000}
    corrections = {'表列 / mm':f0,'方形系数 / mm':f2,'型深 / mm':f3,'上层建筑 / mm':f4,'舷弧 / mm':f5}
    return checks, inputs, corrections, sheer, ap
