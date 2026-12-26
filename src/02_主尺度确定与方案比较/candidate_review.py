"""候选方案在独立目录复核，沿用整船各阶段与课程校核判据。"""
from copy import deepcopy
from concurrent.futures import ProcessPoolExecutor

from course_review import course_review
from freeboard import freeboard_report
from fsgy_surf.config.case import positive
from fsgy_surf.workflow.pipeline import Context, compute_stages
from fsgy_surf.io.files import fingerprint, write_csv
from principal_design import apply_design, screening_table

STAGES = [3, 5, 6, 7, 8, 9, 10, 11, 12, 14]
METRIC = {'balanced':'distance', 'cost':'cost_10k', 'power':'brake_kW',
          'fuel':'fuel_t_day', 'parent':'change'}


def check_candidate(ctx, row):
    cfg = deepcopy(ctx.config)
    apply_design(cfg, dict(mode='auto', chosen=row))
    folder = ctx.cache_root/'candidates'/fingerprint(row['dimensions'])[:16]
    cfg.update(cache_dir=str(folder/'cache'), results_dir=str(folder/'results'))
    trial = Context(cfg, ctx.config_path)
    trial.data[1] = ctx.data[1]
    compute_stages(trial, STAGES, cfg, ctx.config_path, ctx.force)
    fb = {}
    freeboard_report(trial, cfg['hydrostatics']['freeboard'], trial.output(5), fb)
    records, checks = course_review(trial, fb, None)
    issues = [f"{c['编号']} · {c['项目']} · {c['结果']}" for c in records if c['判定'] != '通过']
    issues.extend(f"{c['项目']} · {c['核对结果']}" for c in checks if c['判定'] != '通过')
    curves = [c['curve'] for c in trial.data[11]['cases']]
    fuel = trial.data[14].get('endurance')
    margins = dict(gm_m=min(c['GM_m'] for c in trial.data[10]['summary']),
                   sf_t=max(abs(v) for c in curves for v in c['SF_t']),
                   bm_tm=max(abs(v) for c in curves for v in c['BM_tm']))
    if fb.get('conditions'):
        margins['draft_mm'] = min(c['结构吃水余量 / mm'] for c in fb['conditions'])
        margins['summer_mm'] = min(c['拟定夏季线余量 / mm'] for c in fb['conditions'])
    if fuel:
        margins['range_nm'] = fuel['available_range_nm']-fuel['target_distance_nm']
    limits = cfg['design']['sizing'].get('search', {})
    minimum = limits.get('min_draft_margin_mm', 0.)
    if minimum and 0 <= margins.get('draft_mm', -1) < minimum:
        issues.append(f"结构吃水余量 {margins['draft_mm']:.2f} mm，低于设定值 {minimum:g} mm")
    for key, label in [('sf_t','剪力 / t'), ('bm_tm','弯矩 / t·m')]:
        limit = limits.get('max_'+key)
        if limit is not None:
            margins[key+'_margin'] = limit-margins[key]
            if margins[key]>limit:
                issues.append(f'{label} · 绝对峰值 {margins[key]:.2f} 超过 {limit:g}')
    return dict(code=row['code'], issues=issues, **margins)


def select_reviewed(result, reviews):
    objective = result['search']['objective']
    metric = METRIC[objective]
    rows = {r['code']:r for r in result['rows']}
    valid = [r for r in reviews if not r['issues']]
    # 同一目标值时优先保留艏艉吃水余量较大的方案。
    best = min(valid, key=lambda r:(rows[r['code']][metric], -r['draft_mm'], r['code']), default=None)
    result['reviews'] = reviews
    result['chosen'] = rows[best['code']] if best else None
    result['recommended'] = best['code'] if best else None


def review_one(job):
    ctx, row = job
    print(f"[02.{row['code']}] 整船复核", flush=True)
    try:
        return check_candidate(ctx, row)
    except (ValueError, RuntimeError) as exc:
        return dict(code=row['code'], issues=[str(exc)])


def review_candidates(ctx, result):
    settings = ctx.config['design']['sizing'].get('search', {})
    for key in ('max_sf_t','max_bm_tm','min_draft_margin_mm'):
        if key in settings:
            positive(settings[key], key, allow_zero=key=='min_draft_margin_mm')
    count = settings.get('review_count', 3)
    if type(count) != int or not 0 <= count <= 5:
        raise ValueError('整船复核方案数应为 0～5。')
    if not count and any(k in settings for k in ('max_sf_t','max_bm_tm','min_draft_margin_mm')):
        raise ValueError('已指定整船复核约束，复核方案数至少为 1。')
    if not count or not result['chosen']:
        return
    if not all(ctx.config.get(k) for k in ('loading','criteria','hold_loads','powering')) or not ctx.config.get('hydrostatics',{}).get('freeboard'):
        raise ValueError('整船复核需要配载、稳性衡准、货舱载荷、推进与干舷数据。仅需初筛可将复核数设为 0。')
    metric = METRIC[settings.get('objective','balanced')]
    ordered = sorted((r for r in result['rows'] if not r['issues']),
                     key=lambda r:(not r['pareto'], r[metric], r['distance'], r['code']))
    unique = {}
    for row in ordered:
        unique.setdefault(fingerprint(row['dimensions']), row)
    pool = list(unique.values())[:count]
    workers = settings.get('workers', 2)
    if type(workers) != int or not 1 <= workers <= 5:
        raise ValueError('并行进程数应为 1～5。')
    jobs = [(ctx, row) for row in pool]
    if workers == 1 or len(pool) == 1:
        reviews = list(map(review_one, jobs))
    else:
        with ProcessPoolExecutor(max_workers=min(workers,len(pool))) as executor:
            reviews = list(executor.map(review_one, jobs))
    select_reviewed(result, reviews)
    print(f"[02] 整船复核结束，{sum(not r['issues'] for r in reviews)}/{len(reviews)} 组通过", flush=True)
    write_csv(ctx.output(2)/'review.csv', reviews)


def review_html(reviews):
    rows = [{'方案':r['code'], '最小 GM / m':r.get('gm_m'), '结构吃水余量 / mm':r.get('draft_mm'),
             '夏季线余量 / mm':r.get('summer_mm'), '续航余量 / 海里':r.get('range_nm'),
             '|剪力|峰值 / t':r.get('sf_t'), '|弯矩|峰值 / t·m':r.get('bm_tm'),
             '剪力余量 / t':r.get('sf_t_margin'), '弯矩余量 / t·m':r.get('bm_tm_margin')} for r in reviews]
    return ('<h3>整船复核</h3><p>按装载工况检查浮态、稳性、货舱载荷和纵向平衡，并核对机桨与续航。'
            '剪力与弯矩取全部工况的绝对峰值。未输入许用值的项目仅列峰值。</p>'
            +screening_table(rows, reviews, '复核'))
