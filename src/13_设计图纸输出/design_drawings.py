"""13: Dispatch four drawing substeps and assemble their shared output index."""
from report_layout import document
from importlib import import_module
from pathlib import Path
import numpy as np
from drawing_common import SCOPE, grid_values, slicing_axes
from template_common import load_template
from fsgy_surf.io.files import save_json, write_csv
from fsgy_surf.config.design import principal_summary
from fsgy_surf.reporting.html import table, deadweight_balance_note

DRAWINGS = [('lines_plan', '型线图'), ('typical_section', '典型横剖面图'),
            ('general_arrangement', '总布置图'), ('capacity_plan', '舱容图')]


def lines_grids(settings, template, mesh, dimensions, bounds):
    xmin, xmax, zmax = bounds
    depth = dimensions['depth_m']
    beam = dimensions['beam_m']
    draft = dimensions['design_draft_m']
    default_waterlines = np.r_[np.linspace(depth/8, depth, 8), draft]
    default_buttocks = np.arange(4)*beam/8
    if template:
        default_waterlines = np.r_[np.array(template['lines']['waterlines_m'])*depth/14.6,
                                  draft, dimensions['scantling_draft_m']]
        default_buttocks = np.array(template['lines']['buttocks_m'])*beam/28.8
    default_waterlines = default_waterlines[default_waterlines < zmax]
    return (
        grid_values(settings, 'stations_m', mesh['source_station_x'], xmin, xmax),
        grid_values(settings, 'waterlines_m', default_waterlines, 0, zmax, True),
        grid_values(settings, 'buttocks_m', default_buttocks, 0, beam/2, True),
    )


def configured_coordinate(settings, key, default, lower, upper):
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError) as error:
        raise ValueError(f'drawings.{key} must be a number') from error
    if not lower < value < upper:
        raise ValueError(f'drawings.{key} must be in ({lower:g}, {upper:g}) m')
    return value


def run(ctx):
    settings = ctx.config.get('drawings', {})
    if not isinstance(settings, dict):
        raise ValueError('drawings must be a JSON object')
    types = settings.get('types', [name for name, _ in DRAWINGS])
    valid_types = [name for name, _ in DRAWINGS]
    if not isinstance(types, list) or not types or any(name not in valid_types for name in types):
        raise ValueError('drawings.types must select lines_plan, typical_section, general_arrangement or capacity_plan')
    selected = [(i, name, title) for i, (name, title) in enumerate(DRAWINGS, 1) if name in types]
    template = load_template(settings.get('template', 'mother_35000'))
    geometry, mesh = ctx.data[3], ctx.geometry()
    dimensions = geometry['dimensions']
    vertices, faces = mesh['outer_vertices'], mesh['hydro_faces']
    xmin, xmax = vertices[:, 0].min(), vertices[:, 0].max()
    bounds = xmin, xmax, vertices[:, 2].max()
    depth = dimensions['depth_m']
    stations = waterlines = buttocks = np.empty(0)
    if 'lines_plan' in types:
        stations, waterlines, buttocks = lines_grids(settings, template, mesh, dimensions, bounds)
    section_x = None
    if 'typical_section' in types:
        cargo = next(b for b in geometry['compartments'] if b['id'] == 'HOLD_3')
        midpoint = (cargo['start_m']+cargo['end_m'])/2
        section_x = configured_coordinate(settings, 'section_x_m', midpoint, xmin, xmax)
        if any(abs(section_x-x) < 1e-6 for x in geometry['layout']['bulkhead_centers_x_m']):
            raise ValueError('drawings.section_x_m must lie inside a compartment, away from a transverse bulkhead')
    plan_z = None
    if 'general_arrangement' in types or 'capacity_plan' in types:
        plan_z = configured_coordinate(settings, 'plan_z_m', depth/2, 0, depth)
    arrangement_z = None
    if 'general_arrangement' in types:
        arrangement_z = (geometry['layout']['double_bottom_m']+.1
                         if template and 'plan_z_m' not in settings else plan_z)

    out, name = ctx.output(13), ctx.config.get('name', ctx.case_dir.name)
    ctx.principal_particulars = ctx.data[5]['principal_particulars'] if 5 in ctx.data else principal_summary(ctx)
    particulars_file = out/'principal_particulars.json'
    particulars_csv = out/'principal_particulars.csv'
    save_json(particulars_file, ctx.principal_particulars)
    write_csv(particulars_csv, ctx.principal_particulars['rows'])
    # 字高随图幅长度调整，不改变模型空间的真实几何比例。
    drawing = dict(template=template, name=name, slicers=slicing_axes(vertices, faces),
                   stations=stations, waterlines=waterlines, buttocks=buttocks,
                   section_x=section_x, plan_z=plan_z, arrangement_z=arrangement_z, bounds=bounds,
                   height=dimensions['lbp_m']/180)
    details = dict(reference_structure_details=False, section_blocks=[], offsets_file=None, stations_file=None,
                   section_points_file=None, capacity_plan_file=None)
    files = []
    for number, module_name, title in selected:
        print(f'[13.{number}] {module_name}', flush=True)
        details.update(import_module(module_name).run(ctx, drawing))
        files.append(dict(title=title, dxf=str(out/f'{module_name}.dxf'), svg=str(out/f'{module_name}.svg'),
                          dimension_unit='mm' if template or module_name == 'capacity_plan' else 'm'))

    print('[13.5] drawing_index', flush=True)
    index_file = out/'index.html'
    metadata_file = out/'drawings.json'
    artifact_files = [str(path) for path in (index_file, metadata_file, particulars_file, particulars_csv)]
    artifact_files.extend(item[ext] for item in files for ext in ('dxf', 'svg'))
    artifact_files.extend(path for key, path in details.items() if key.endswith('_file') and path)
    result = dict(dimensions=dimensions, dxf_version='R2010', dxf_unit='mm', model_scale='1:1',
        coordinate_unit='m', coordinates=geometry['coordinates'], model_scope=SCOPE,
        template=template['name'] if template else 'simple',
        drawing_types=[module_name for _, module_name, _ in selected],
        dimension_units={Path(item['dxf']).stem: item['dimension_unit'] for item in files},
        principal_particulars_file=str(particulars_file),
        font_rendering='DengXian TTF; CJK glyph contours in DXF; all glyph contours in SVG',
        stations_m=stations.tolist(), waterlines_m=waterlines.tolist(), buttocks_m=buttocks.tolist(),
        section_x_m=section_x, plan_z_m=plan_z, general_arrangement_plan_z_m=arrangement_z,
        files=files, index_file=str(index_file),
        artifact_files=artifact_files, **details)
    cards = ''.join(f'<section><h3>{item["title"]}</h3><p><a href="{Path(item["dxf"]).name}">下载 DXF</a> · '
                    f'<a href="{Path(item["svg"]).name}">打开 SVG</a></p>'
                    f'<button type="button" class="inspect">放大与图层</button>'
                    f'<img loading="lazy" class="drawing" src="{Path(item["svg"]).name}" alt="{item["title"]}"></section>' for item in files)
    links = [('drawings.json', '图纸参数'), ('principal_particulars.csv', '主参数核对CSV')]
    if details['offsets_file']:
        links.append(('offsets.csv', '型值表CSV'))
    if details['section_points_file']:
        links.extend([('stations.csv', '站位表'), ('section_points.csv', '目标横剖型值')])
    check_note = ''
    if details.get('intersections_file'):
        links.append(('line_intersections.csv', '三视图交点核对'))
        check_note = (f'<p class="note">型线取自 {details["line_faces"]:,} 个三角面。'
                      f'三视图核对 {details["intersection_count"]} 个交点，'
                      f'最大投影偏差 {details["max_gap_mm"]:.4g} mm。</p>')
    if details['capacity_plan_file']:
        links.append(('capacity_plan.csv', '舱容数据CSV'))
    if details.get('arrangement_file'):
        links.extend([('arrangement.json', '总布置数据'), ('crane_coverage.csv', '吊机覆盖核对')])
    comparison = table([dict(参数=r['label'], 单位=r['unit'], 设计输入=r['input_value'],
                             复算或采用值=r['calculated_value'], 差值=r['difference'])
                        for r in ctx.principal_particulars['rows']])
    scope = ('船体和舱室来自计算模型。甲板室底图沿用母型，舱口、吊机定位和机舱设备预留按本船方案绘制。'
             if details.get('arrangement_file') else SCOPE)
    body = ('<h3>图纸说明</h3><p>DXF R2010，主图比例 1∶1，局部比例见图。母型版式标注单位为 mm，简化版式为 m。'
            '舱容图标注单位为 mm，舱容表采用 m³ 和 m。</p>'
            f'<p>{scope} 母型模板中的纵骨、开孔、梁拱及围板为参考图示，不计入计算模型。</p>'
            '<p>图纸采用 CAD 深色背景配色。中文显示为轮廓，原文保留在关闭的 TEXT_EDITABLE 图层。'
            '在 CAD 中打开 DXF 后可另存为 DWG。</p>'
            + check_note + '<h3>设计输入与复算</h3><p>性能参数按结构吃水核对，空船重量取本次采用值。</p>'
            + deadweight_balance_note(ctx.principal_particulars) + comparison + cards)
    page = document(name, '设计图纸', {13: body + VIEWER}, geometry['dimensions'], links,
                    extra_style=VIEWER_STYLE)
    index_file.write_text(page, encoding='utf-8')
    save_json(metadata_file, result)
    print(f'Design drawings: {index_file}', flush=True)
    return result


VIEWER_STYLE = """
.inspect, .sheet-tools button { border:1px solid var(--line); background:var(--panel); color:var(--accent);
  padding:.35rem .7rem; border-radius:.3rem; cursor:pointer; font:inherit; font-size:.875rem; }
.inspect { margin:0 0 .65rem 1rem; }
#sheet { padding:0; border:1px solid var(--line); color:var(--ink); background:var(--paper);
  width:96vw; height:94dvh; max-width:98vw; max-height:98dvh; }
#sheet[open] { display:flex; flex-direction:column; }
#sheet::backdrop { background:#071c2de0; }
.sheet-tools { display:flex; flex-wrap:wrap; align-items:center; padding:.6rem; gap:.6rem; font-size:.875rem; }
.sheet-tools input { accent-color:var(--accent); }
#sheet iframe { flex:1; border:0; width:100%; min-height:0; background:#10141c; }
#sheet-close { margin-left:auto; }
@media print { .inspect, #sheet[open] { display:none; } }
"""

VIEWER = """
<dialog id="sheet" aria-labelledby="sheet-title">
<div class="sheet-tools">
<strong id="sheet-title"></strong>
<button type="button" data-action="in">放大</button>
<button type="button" data-action="out">缩小</button>
<button type="button" data-action="reset">复位</button>
<label><input type="checkbox" value="GRID" checked>网格</label>
<label><input type="checkbox" value="TEXT" checked>文字</label>
<label><input type="checkbox" value="DIMENSIONS" checked>尺寸</label>
<label><input type="checkbox" value="ST_" checked>横剖线</label>
<label><input type="checkbox" value="WL_" checked>水线</label>
<label><input type="checkbox" value="BT_" checked>纵剖线</label>
<button type="button" id="sheet-close">关闭</button></div>
<iframe title="图纸放大查看"></iframe></dialog>
<script>
const sheet = document.getElementById('sheet');
const frame = sheet.querySelector('iframe');
for (const button of document.querySelectorAll('.inspect')) {
  button.onclick = () => {
    const image = button.nextElementSibling;
    document.getElementById('sheet-title').textContent = image.alt;
    for (const item of sheet.querySelectorAll('input')) {
      item.checked = true;
      item.parentElement.hidden = item.value.endsWith('_') && image.alt!=='型线图';
    }
    frame.src = image.src;
    sheet.showModal();
  };
}
for (const button of sheet.querySelectorAll('[data-action]')) {
  button.onclick = () => frame.contentWindow.postMessage({drawing:button.dataset.action}, '*');
}
sheet.onchange = e => frame.contentWindow.postMessage({drawing:e.target.value,visible:e.target.checked}, '*');
document.getElementById('sheet-close').onclick = () => sheet.close();
sheet.onclose = () => frame.removeAttribute('src');
</script>
"""
