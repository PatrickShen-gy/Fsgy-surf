"""Case configuration, relative paths and user-provided loading data."""
from pathlib import Path, PureWindowsPath
import math
from fsgy_surf import STAGE_DIRS
from fsgy_surf.io.files import read_json

TASKS = {
    'input': 1, 'principal_design': 2, 'geometry': 3, 'bonjean': 4, 'hydrostatics': 5,
    'compartments': 6, 'weights': 7, 'equilibrium': 8, 'stability': 9,
    'criteria': 10, 'longitudinal': 11, 'hold_loads': 12, 'drawings': 13,
    'powering': 14, 'design_assessment': 15, 'report': 16,
}
CASE_OUTPUT_NAMES = {'by-config', 'run.json', 'report_01_06.html',
                     *STAGE_DIRS.values(), *(f'{number:02d}' for number in TASKS.values())}


def positive(value, name, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{name} must be numeric')
    if not math.isfinite(value) or value < 0 or (not allow_zero and value == 0):
        raise ValueError(f'{name} must be finite and {"nonnegative" if allow_zero else "positive"}')
    return float(value)


def resolve_case_path(path):
    path = Path(path).resolve()
    return path / 'case.json' if path.is_dir() else path


def case_directory(case_path, directory):
    base = case_path.parent / directory
    if case_path.name == 'case.json':
        return base
    stem = case_path.stem
    if stem.casefold() in CASE_OUTPUT_NAMES:
        base /= 'by-config'
    return base / stem


def read_loading(case_path, loading):
    if isinstance(loading, str):
        loading = read_json((case_path.parent / loading).resolve())
    if loading is None:
        return None
    cases = loading['cases']
    if not cases or len({case['case_id'] for case in cases}) != len(cases):
        raise ValueError('loading.cases must contain unique case_id values')
    allowed = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-'
    for case in cases:
        ident = case['case_id']
        if not isinstance(ident, str) or not ident or any(char not in allowed for char in ident):
            raise ValueError('case_id accepts only letters, digits, underscore and hyphen')
    return loading


def load_case(path):
    path = resolve_case_path(path)
    config = read_json(path)
    if config.get('schema_version') != '1.0':
        raise ValueError('case.json requires schema_version = "1.0"')
    mother = config['mother_ship']
    if mother.get('adapter') != 'mother_ship_offsets_v1':
        raise ValueError('Supported DXF adapter: mother_ship_offsets_v1')
    drawings = mother['drawings']
    required = ('lines', 'general_arrangement', 'typical_section')
    for role in required:
        drawing = (path.parent / drawings[role]).resolve()
        if not drawing.is_file() or drawing.suffix.lower() != '.dxf':
            raise ValueError(f'mother_ship.drawings.{role}: DXF file not found: {drawing}')
        drawings[role] = str(drawing)
    if len({Path(drawings[r]).name for r in required}) != len(required):
        raise ValueError('The three drawings must have different file names')
    design = config['design']
    if design.get('method', 'affine') != 'affine':
        raise ValueError('Supported design method: affine')
    target = design.setdefault('target_dimensions', {})
    sizing = design.get('sizing', {})
    if sizing.get('mode', 'manual') not in ('manual', 'approx', 'semi', 'auto'):
        raise ValueError('主尺度模式应选 manual、approx、semi 或 auto。')
    if sizing.get('condition', 'summer') not in ('summer', 'design', 'scantling'):
        raise ValueError('载重条件应选 summer、design 或 scantling。')
    if sizing.get('mode', 'manual') != 'manual' and not design.get('target_deadweight_t'):
        raise ValueError('近似、半自动和全自动定尺度需要目标载重量。')
    dimensions = ('loa_m', 'lbp_m', 'beam_m', 'depth_m', 'design_draft_m', 'scantling_draft_m')
    if not isinstance(target, dict):
        raise ValueError('design.target_dimensions must be an object')
    for key in dimensions:
        if key in target:
            positive(target[key], f'design.target_dimensions.{key}')
    selected_keys = dimensions if sizing.get('mode','manual')=='manual' else (
        sizing.get('locked', dimensions[2:]) if sizing.get('mode')=='semi' else ())
    for key in ('design_draft_m', 'scantling_draft_m'):
        if (key in selected_keys and 'depth_m' in selected_keys and 'depth_m' in target
                and key in target and target[key] > target['depth_m']):
            raise ValueError(f'{key} must not exceed depth_m')
    parameters = design.get('target_parameters', {})
    if not isinstance(parameters, dict):
        raise ValueError('design.target_parameters must be an object')
    for key in ('displacement_t', 'lightweight_t', 'deadweight_t', 'block_coefficient'):
        if key in parameters:
            positive(parameters[key], f'design.target_parameters.{key}')
    if parameters.get('block_coefficient', 0) > 1:
        raise ValueError('block_coefficient must not exceed 1')
    if 'target_deadweight_t' in design:
        positive(design['target_deadweight_t'], 'design.target_deadweight_t')
    environment = config.setdefault('environment', {})
    environment.setdefault('water_density_t_m3', 1.025)
    positive(environment['water_density_t_m3'], 'water_density_t_m3')
    positive(environment.setdefault('hydro_shell_thickness_mm', 0.), 'hydro_shell_thickness_mm', True)
    mesh = config.setdefault('mesh', {})
    mesh.setdefault('samples', 129)
    mesh.setdefault('subdivisions', 8)
    mesh.setdefault('loft_method', 'pchip')
    if mesh['loft_method'] not in ('pchip', 'linear', 'surface', 'adaptive'):
        raise ValueError('mesh.loft_method must be pchip, linear, surface or adaptive')
    positive(mesh.setdefault('chord_tolerance_mm', 12.), 'mesh.chord_tolerance_mm')
    for key in ('middle_delta_m', 'fore_shift_m', 'aft_shift_m'):
        value = mesh.get(key, 0.)
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f'mesh.{key} 应为有限数值，单位 m')
    if 'sac_shift_m' in mesh:
        shifts = mesh['sac_shift_m']
        if not isinstance(shifts,list) or len(shifts)!=4 or not all(
                type(x) in (float,int) and math.isfinite(x) for x in shifts):
            raise ValueError('SAC 移站量应依次填写 3、6、15、18 站的四个数值。')
    if 'study_kg_m' in mesh:
        positive(mesh['study_kg_m'], 'mesh.study_kg_m')
    if 'target_cp' in mesh and 'target_cb' in mesh:
        raise ValueError('给定中横剖面时 Cb = Cp × Cm，请选择 Cb 或 Cp 作为约束。')
    if 'target_cb' in mesh or 'target_cp' in mesh or 'target_lcb_m' in mesh:
        if not 0 < positive(mesh.get('target_cb', mesh.get('target_cp')), 'Cb / Cp') < 1:
            raise ValueError('设计吃水方形系数或棱形系数应介于 0 与 1 之间。')
        positive(mesh.get('target_lcb_m'), 'mesh.target_lcb_m')
        if mesh.get('fore_shift_m') or mesh.get('aft_shift_m'):
            raise ValueError('反求移站量时请将前、后体手动移站量设为零。')
    if type(mesh.get('preserve_ends', False)) is not bool:
        raise ValueError('mesh.preserve_ends 应为布尔值')
    if mesh.get('local_refine') and mesh['loft_method'] != 'adaptive':
        raise ValueError('局部加密需要双向自适应曲面。')
    if type(mesh.get('convergence', False)) is not bool:
        raise ValueError('mesh.convergence 应为布尔值')
    for key, minimum in [('samples', 16), ('subdivisions', 1)]:
        if type(mesh[key]) is not int or mesh[key] < minimum:
            raise ValueError(f'mesh.{key} must be an integer >= {minimum}')
    for key, default in [('shell_thickness_mm', 12.), ('bulkhead_thickness_mm', 8.),
                         ('partition_thickness_mm', 8.)]:
        positive(mesh.setdefault(key, default), f'mesh.{key}')
    mesh.setdefault('bow_closure', 'nominal')
    if mesh['bow_closure'] not in ('nominal', 'station'):
        raise ValueError('mesh.bow_closure must be nominal or station')
    bulb_supported = mesh['loft_method'] != 'linear' and mesh['bow_closure'] == 'nominal'
    mesh.setdefault('bulbous_bow', bulb_supported)
    if type(mesh['bulbous_bow']) is not bool or (mesh['bulbous_bow'] and not bulb_supported):
        raise ValueError('mesh.bulbous_bow 必须为布尔值，启用时需使用 pchip、surface 或 adaptive 及 nominal。')
    config.setdefault('tasks', ['geometry', 'bonjean', 'hydrostatics', 'compartments', 'report'])
    if not config['tasks'] or any(task not in TASKS for task in config['tasks']):
        raise ValueError(f'tasks must be a nonempty list selected from {list(TASKS)}')
    settings = config.get('drawings', {})
    if not isinstance(settings, dict):
        raise ValueError('drawings must be an object')
    if 'line_tolerance_mm' in settings:
        positive(settings['line_tolerance_mm'], 'drawings.line_tolerance_mm', allow_zero=True)
    revision = settings.get('revision', '')
    if not isinstance(revision, str):
        raise ValueError('drawings.revision must be a relative directory path')
    revision_path = PureWindowsPath(revision)
    if revision_path.anchor or '..' in revision_path.parts:
        raise ValueError('drawings.revision must be relative to results/13_设计图纸输出')
    if revision:
        settings['revision'] = revision_path.as_posix()
    loading = read_loading(path, config.get('loading'))
    if loading is not None:
        config['loading'] = loading
    return config, path
