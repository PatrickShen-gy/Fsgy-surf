"""Read-only, dedicated report for geometry and performance stages 01-06."""
from collections import defaultdict
from pathlib import Path
import csv
import html
import math

from fsgy_surf import STAGE_DIRS
from fsgy_surf.config.case import case_directory, resolve_case_path
from fsgy_surf.io.files import read_json
from fsgy_surf.reporting.html import chart, table, deadweight_balance_note
from report_layout import DIMENSIONS, document, relative_url

PURPOSES = {'cargo': '货舱', 'ballast_water': '压载水', 'fresh_water': '淡水',
            'diesel_oil': '柴油', 'service_liquid': '杂用液体',
            'fuel_oil': '燃油', 'lubricating_oil': '滑油', 'machinery': '机舱',
            'void': '空舱', 'unassigned': '未指定用途'}
HYDRO = [('DISP', '排水量', 't'), ('VOLM', '型排水体积', 'm³'),
         ('WLA', '水线面投影面积', 'm²'), ('WSA', '湿表面积', 'm²'),
         ('LCB', '纵向浮心 LCB', 'm'), ('VCB', '垂向浮心 VCB', 'm'),
         ('LCA', '纵向漂心 LCF', 'm'), ('KMT', '横稳心高度 KMT', 'm'),
         ('KML', '纵稳心高度 KML', 'm'), ('TCP', '每厘米吃水吨数 TPC', 't/cm'),
         ('MCT', '每厘米纵倾力矩 MCT', 't·m/cm'), ('CB', '方形系数 CB', '—'),
         ('CM', '中横剖面系数 CM', '—'), ('CP', '棱形系数 CP', '—'),
         ('CW', '水线面系数 CW', '—')]


def escape(value):
    return html.escape(str(value), quote=True)


def required(path):
    if not path.is_file():
        raise FileNotFoundError(f'缺少计算产物：{path}。请先通过 main.py 完成 01—06 计算。')
    return path


def read_table(path):
    def number(value):
        if value == '':
            return None
        if value in ('True', 'False'):
            return value == 'True'
        try:
            result = float(value)
            return result if math.isfinite(result) else None
        except ValueError:
            return value
    with required(path).open(encoding='utf-8-sig', newline='') as stream:
        return [{key: number(value) for key, value in row.items()} for row in csv.DictReader(stream)]


def select_panels(group, label, items, selected=0):
    options, panels = [], []
    for i, (label, body) in enumerate(items):
        options.append(f'<option value="{i}"{" selected" if i == selected else ""}>{escape(label)}</option>')
        panels.append(f'<div data-panel="{group}-{i}"{" hidden" if i != selected else ""}>{body}</div>')
    return (f'<label class="selector">{label} <select data-switch="{group}">'
            + ''.join(options) + '</select></label>' + ''.join(panels))


def plot(title, xs, ys, xlabel, ylabel):
    return chart(title, [(title, xs, ys)], xlabel, ylabel)


def results_directory(case_path, config):
    if 'results_dir' in config:
        return (case_path.parent / config['results_dir']).resolve()
    results = case_directory(case_path, 'results')
    legacy = case_path.parent / 'results'
    manifest = legacy / 'run.json'
    if results != legacy and not results.exists() and manifest.is_file():
        saved_case = read_json(manifest).get('config_file')
        if saved_case and Path(saved_case).resolve() == case_path:
            return legacy
    return results


def generate_report(case_path, output=None):
    case_path = resolve_case_path(case_path)
    config = read_json(required(case_path))
    results = results_directory(case_path, config)
    output = Path(output).resolve() if output is not None else results/'report_01_06.html'
    mother = read_json(required(results/STAGE_DIRS[1]/'mother_ship.json'))
    geometry = read_json(required(results/STAGE_DIRS[3]/'geometry.json'))
    hydro = read_json(required(results/STAGE_DIRS[5]/'hydrostatics.json'))
    capacities = read_json(required(results/STAGE_DIRS[6]/'capacities.json'))['compartments']
    bonjean = read_table(results/STAGE_DIRS[4]/'bonjean.csv')
    hydro_rows = read_table(results/STAGE_DIRS[5]/'hydrostatics.csv')
    filling = read_table(results/STAGE_DIRS[6]/'filling_curves.csv')
    levels = read_table(results/STAGE_DIRS[6]/'level_curves.csv')

    def link(path, label):
        relative = relative_url(required(path), output.parent)
        return f'<a href="{escape(relative)}">{escape(label)}</a>'

    sections = {}
    source_rows = []
    role_names = {'lines': '型线图', 'general_arrangement': '总布置图', 'typical_section': '典型横剖面图'}
    for role, filename in mother['drawings'].items():
        source_rows.append({'图纸用途': role_names.get(role, role), '文件': Path(filename).name})
    dimensions = table([{'参数': f'{label} / m', '母型': mother['dimensions'].get(key),
                         '设计船型': geometry['dimensions'].get(key)} for key, label in DIMENSIONS])
    body = '<h3>输入图纸</h3>'+table(source_rows)+'<h3>主尺度</h3>'+dimensions
    body += '<p class="note">主尺度取自已保存的计算结果。坐标原点为 AP／CL／BL；X 向艏、Y 向左舷、Z 自基线向上。长度单位为 m。</p>'
    body += '<p>'+link(results/STAGE_DIRS[1]/'mother_ship.json', '母型输入数据 JSON')+'</p>'
    sections[1] = body
    from principal_design import summary
    sections[2] = summary(read_json(required(results/STAGE_DIRS[2]/'principal_design.json')))

    sx, sy, sz = geometry['scale_xyz']
    overhang_scale = geometry.get('longitudinal_mapping', {}).get('overhang_scale', sx)
    body = table([{'垂线间纵向缩放': sx, '艏艉伸出段缩放': overhang_scale, '横向缩放': sy, '垂向缩放': sz,
                   '空间区块数': len(geometry['compartments']),
                   '已建钢结构质量 / t': geometry['structure_mass_t']}])
    if geometry.get('bulbous_bow_file'):
        body += '<p>'+link(results/STAGE_DIRS[3]/'bulbous_bow.json', '球鼻艏系数、主尺度倍率与母型留点误差')+'</p>'
    viewer_url = relative_url(required(results/STAGE_DIRS[3]/'ship.html'), output.parent)
    body += f'<iframe class="model" src="{viewer_url}" title="三维船体与空间分舱" loading="lazy"></iframe>'
    space_rows = []
    for block in geometry['compartments']:
        center = block['center_m']
        space_rows.append({'编号': block['id'], '名称': block['name'],
            '用途': PURPOSES.get(block['purpose'], block['purpose']),
            '起点 X / m': block['start_m'], '终点 X / m': block['end_m'],
            '容积 / m³': block['volume_m3'], 'CGX / m': center[0], 'CGY / m': center[1], 'CGZ / m': center[2]})
    body += '<h3>空间区块</h3>'+table(space_rows)
    body += '<p class="note">空间边界和用途继承 03 的重建模型。已建钢结构质量包含船壳及主隔板，作为所建材料域的质量输出。</p>'
    body += '<p>'+link(results/STAGE_DIRS[3]/'spatial_blocks.csv', '空间区块 CSV')+' · '+link(results/STAGE_DIRS[3]/'steel_materials.csv', '钢结构材料 CSV')+'</p>'
    sections[3] = body

    by_station = defaultdict(list)
    for row in bonjean:
        by_station[row['x_m']].append(row)
    items = []
    for x, rows in sorted(by_station.items()):
        rows.sort(key=lambda row: row['draft_m'])
        drafts = [row['draft_m'] for row in rows]
        body = '<div class="plots">'+plot('横剖面积', drafts, [r['area_m2'] for r in rows], '吃水 / m', '面积 / m²')
        body += plot('对基线的一次面积矩', drafts, [r['moment_bl_m3'] for r in rows], '吃水 / m', '面积矩 / m³')+'</div>'
        body += table([{'吃水 / m': r['draft_m'], '面积 / m²': r['area_m2'],
            '基线面积矩 / m³': r['moment_bl_m3'], '剖面中心 Z / m': r['centroid_z_m'],
            '水线宽 / m': r['waterline_breadth_m']} for r in rows])
        items.append((f'纵坐标 {x:g} m', body))
    stations = sorted(by_station)
    selected = min(range(len(stations)), key=lambda i: abs(stations[i]-geometry['dimensions']['lbp_m']/2))
    body = f'<p>共 {len(stations)} 个站位、{len(bonjean)} 组面积和面积矩结果。</p>'
    body += select_panels('bonjean', '站位', items, selected)+'<p>'+link(results/STAGE_DIRS[4]/'bonjean.csv', '完整邦戎 CSV')+'</p>'
    sections[4] = body

    point = hydro['design_point']
    body = f'<p>设计吃水 {point["draft_m"]:g} m，纵倾 {point["trim_m"]:g} m；水密度 {hydro["water_density_t_m3"]:g} t/m³，排水量一阶外板修正厚度 {hydro["hydro_shell_thickness_m"]*1000:g} mm。</p>'
    body += table([{'指标': label, '设计吃水计算值': point.get(key), '单位': unit} for key, label, unit in HYDRO])
    scantling_point = hydro.get('scantling_point')
    if scantling_point:
        body += f'<h3>结构吃水 Ts（{scantling_point["draft_m"]:g} m）</h3>'
        body += table([{'指标': label, '结构吃水计算值': scantling_point.get(key), '单位': unit}
                       for key, label, unit in HYDRO])
    particulars = hydro.get('principal_particulars', {})
    if particulars.get('rows'):
        body += '<h3>设计输入与复算</h3>'+deadweight_balance_note(particulars)+table([
            {'参数': row['label'], '单位': row['unit'], '设计输入': row['input_value'],
             '复算或采用值': row['calculated_value'], '差值': row['difference']}
            for row in particulars['rows']])
    by_trim = defaultdict(list)
    for row in hydro_rows:
        by_trim[row['trim_m']].append(row)
    items = []
    plot_keys = {'DISP', 'VOLM', 'KMT', 'KML', 'LCB', 'WSA'}
    for trim, rows in sorted(by_trim.items()):
        rows.sort(key=lambda row: row['draft_m'])
        body_trim = '<div class="plots">'
        for key, label, unit in HYDRO:
            if key in plot_keys:
                body_trim += plot(label, [r['draft_m'] for r in rows], [r[key] for r in rows], '吃水 / m', unit)
        body_trim += '</div>'+table([dict({'吃水 / m': row['draft_m']}, **{
            f'{label} / {unit}': row.get(key) for key, label, unit in HYDRO},
            **{'水面到达封顶': '是' if row.get('deck_limit_reached') else '否'}) for row in rows])
        items.append((f'纵倾 {trim:g} m', body_trim))
    body += '<h3>各吃水曲线与结果表</h3>'+select_panels('hydro', '纵倾', items)
    body += '<p>'+link(results/STAGE_DIRS[5]/'hydrostatics.csv', '完整静水力 CSV')+'</p>'
    sections[5] = body

    by_fill, by_level = defaultdict(list), defaultdict(list)
    for row in filling:
        by_fill[row['geometry_id']].append(row)
    for row in levels:
        by_level[row['geometry_id']].append(row)
    body = table([{'编号': c['id'], '名称': c['name'], '容积 / m³': c['volume_m3'],
        'CGX / m': c['CGX_m'], 'CGY / m': c['CGY_m'], 'CGZ / m': c['CGZ_m'],
        '底高 / m': c['bottom_m'], '顶高 / m': c['top_m'],
        '最大自由液面 IT / m⁴': c['maximum_free_surface_IT_m4']} for c in capacities])
    items = []
    for capacity in capacities:
        ident = capacity['id']
        fills = sorted(by_fill[ident], key=lambda row: row['requested_fill_fraction'])
        liquid = sorted(by_level[ident], key=lambda row: row['level_BL_m'])
        detail = '<div class="plots">'+plot('液位与舱容', [r['level_BL_m'] for r in liquid],
            [r['volume_m3'] for r in liquid], '液位 Z / m', '容积 / m³')
        detail += plot('装载率与重心高度', [r['requested_fill_fraction']*100 for r in fills],
            [r['CGZ_m'] for r in fills], '装载率 / %', 'CGZ / m')
        detail += plot('自由液面惯性矩', [r['level_BL_m'] for r in liquid],
            [r['free_surface_IT_m4'] for r in liquid], '液位 Z / m', 'IT / m⁴')+'</div>'
        detail += table([{'装载率 / %': r['requested_fill_fraction']*100, '液位 / m': r['level_BL_m'],
            '容积 / m³': r['volume_m3'], 'CGX / m': r['CGX_m'], 'CGY / m': r['CGY_m'], 'CGZ / m': r['CGZ_m'],
            '自由液面 IT / m⁴': r['free_surface_IT_m4']} for r in fills])
        items.append((f'{ident} · {capacity["name"]}', detail))
    body += '<h3>逐区块装载曲线</h3>'+select_panels('capacity', '空间区块', items)
    body += '<p class="note">装载曲线按水平液面计算；自由液面惯性矩表示区块装液体时的几何属性。空舱的重心栏留空。</p>'
    body += '<p>'+link(results/STAGE_DIRS[6]/'capacities.csv', '舱容 CSV')+' · '+link(results/STAGE_DIRS[6]/'filling_curves.csv', '装载曲线 CSV')+' · '+link(results/STAGE_DIRS[6]/'level_curves.csv', '液位曲线 CSV')+'</p>'
    sections[6] = body

    name = config.get('name', case_path.parent.name)
    page = document(name, '01—06 计算报告', sections, geometry['dimensions'],
                    [(viewer_url, '打开三维模型')])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding='utf-8')
    return output


