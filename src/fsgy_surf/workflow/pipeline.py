"""One entry point, dependency ordering and per-case reusable stage artifacts."""
from pathlib import Path
from importlib import import_module
import time
from shutil import copyfile
import numpy as np
from fsgy_surf import SOURCE, STAGE_DIRS
from fsgy_surf.config.case import TASKS, case_directory, load_case
from fsgy_surf.config.design import lightweight_value
from fsgy_surf.io.files import digest, fingerprint, read_json, save_json

MODULES = {
    1: 'read_dxf', 2: 'principal_design', 3: 'cad_reconstruction', 4: 'bonjean_calculation',
    5: 'hydrostatics_calculation', 6: 'tank_capacity_calculation',
    7: 'weight_cg_calculation', 8: 'equilibrium_calculation',
    9: 'stability_calculation', 10: 'stability_criteria',
    11: 'longitudinal_strength', 12: 'hold_mass_check', 13: 'design_drawings',
    14: 'powering', 15: 'design_assessment', 16: 'run_pipeline',
}
DEPENDENCIES = {1: [], 2: [1], 3: [2], 4: [3], 5: [3], 6: [3], 7: [6],
                8: [7], 9: [8], 10: [9], 11: [8], 12: [8], 13: [3], 14: [5, 8],
                15: [14], 16: []}
CONFIG_KEYS = {
    1: ['mother_ship'], 2: ['name', 'design', 'mesh', 'environment', 'loading', 'compartments', 'powering', 'design_assessment', 'hydrostatics',
        'capacity', 'stability', 'criteria', 'longitudinal', 'hold_loads', 'drawings', 'tasks'],
    3: ['design', 'mesh', 'compartments', 'environment'],
    4: ['bonjean'], 5: ['hydrostatics', 'environment', 'design'],
    6: ['capacity', 'environment'],
    7: ['loading', 'environment', 'design'], 8: ['environment', 'design'], 9: ['stability', 'environment'],
    10: ['name', 'criteria', 'environment'], 11: ['longitudinal', 'environment'],
    12: ['hold_loads'], 
    13: ['name', 'drawings', 'design', 'environment'],
    14: ['name', 'powering'],
    15: ['name', 'design_assessment'], 16: ['name', 'tasks', 'operations'],
}
# Some stages use a numerical class from another stage without needing its output table.
# Track those code dependencies separately from the calculation/data dependencies.
CODE_DEPENDENCIES = {2: [3, 5, 6, 7, 8, 9, 10, 11, 12, 16, 14, 15], 3: [4, 5, 9], 5: [4], 6: [5], 8: [5], 9: [5], 10: [16, 13], 11: [4], 13: [5, 16], 14: [16],
                     15: [14]}
POWERING_CASE_KEYS = ('ballast_case_id', 'voyage_departure_case_id', 'voyage_arrival_case_id')
POWERING_TASKS = ('powering', 'design_assessment')


def code_files(number):
    stages = set()
    def include(n):
        stages.add(n)
        for dependency in CODE_DEPENDENCIES.get(n, []):
            if dependency not in stages:
                include(dependency)
    include(number)
    files = [p for n in stages for folder in SOURCE.glob(f'{n:02d}_*')
             for p in folder.iterdir() if (n != 16 or number == 16 or p.name in ('report_layout.py', 'freeboard.py', 'course_review.py'))
             and p.suffix in ('.py', '.html', '.json')]
    if number == 13:
        files.extend(p for root in SOURCE.glob('13_*/templates') for p in root.rglob('*')
                     if p.is_file() and p.suffix in ('.json', '.dxf'))
    return sorted(files)


class Context:
    def __init__(self, config, config_path):
        config_path = Path(config_path).resolve()
        self.force = False
        self.config = config
        self.config_path = config_path
        self.case_dir = config_path.parent
        cache_dir = config.get('cache_dir', case_directory(config_path, 'cache'))
        results_dir = config.get('results_dir', case_directory(config_path, 'results'))
        self.cache_root = (self.case_dir / cache_dir).resolve()
        self.result_root = (self.case_dir / results_dir).resolve()
        if self.cache_root == self.result_root:
            raise ValueError('cache_dir and results_dir must be different')
        self.data = {}
        self.run_records = []
        self._arrays = {}
        self._slicer = None
        self._hydro = None
        self._tanks = {}
        self._fills = {}
        self._fill_samples_loaded = False

    def cache(self, number):
        path = self.cache_root / f'{number:02d}'
        path.mkdir(parents=True, exist_ok=True)
        return path

    def output(self, number):
        path = self.result_root / STAGE_DIRS[number]
        if number == 13:
            path = path / self.config.get('drawings', {}).get('revision', '')
        path.mkdir(parents=True, exist_ok=True)
        return path

    def arrays(self, path):
        key = str(path)
        if key not in self._arrays:
            with np.load(path, allow_pickle=False) as archive:
                self._arrays[key] = {name: archive[name] for name in archive.files}
        return self._arrays[key]

    def geometry(self):
        return self.arrays(self.data[3]['mesh_file'])

    def slicer(self):
        if self._slicer is None:
            from bonjean_calculation import MeshSlicer
            mesh = self.geometry()
            self._slicer = MeshSlicer(mesh['outer_vertices'], mesh['hydro_faces'])
        return self._slicer

    def hydro(self):
        if self._hydro is None:
            from hydrostatics_calculation import HydrostaticCalculator
            env = self.config['environment']
            dimensions = self.data[3]['dimensions']
            self._hydro = HydrostaticCalculator.from_npz(
                self.data[3]['mesh_file'], lbp=dimensions['lbp_m'],
                beam=dimensions['beam_m'], xref=dimensions['lbp_m'] / 2,
                rho=env['water_density_t_m3'],
                shell_thickness=env['hydro_shell_thickness_mm'] / 1000)
        return self._hydro

    def tank(self, ident):
        if ident not in self._tanks:
            from tank_capacity_calculation import TankCalculator
            mesh = self.arrays(self.data[3]['compartments_file'])
            if ident + '_vertices' not in mesh:
                raise ValueError(f'Unknown geometry_id: {ident}')
            block = next(space for space in self.data[3]['compartments'] if space['id'] == ident)
            self._tanks[ident] = TankCalculator(mesh[ident + '_vertices'], mesh[ident + '_faces'],
                                               full_properties=block)
        return self._tanks[ident]

    def fill(self, ident, fraction):
        fraction = float(fraction)
        if not self._fill_samples_loaded and 6 in self.data:
            self._fill_samples_loaded = True
            for row in read_json(self.data[6]['filling_file']):
                self._fills[(row['geometry_id'], round(row['requested_fill_fraction'], 12))] = {
                    k: v for k, v in row.items() if k != 'geometry_id'}
        key = (ident, round(fraction, 12))
        if key not in self._fills:
            self._fills[key] = self.tank(ident).at_fill(fraction)
        return dict(self._fills[key])


def selected_stages(config):
    selected = set()
    def include(number):
        for dependency in DEPENDENCIES[number]:
            include(dependency)
        selected.add(number)
    for task in config['tasks']:
        include(TASKS[task])
    if selected.intersection(range(7, 13)) and not config.get('loading'):
        raise ValueError('The selected tasks require user-supplied loading.cases')
    if 10 in selected and not config.get('criteria'):
        raise ValueError('criteria task requires criteria settings')
    if 12 in selected and not config.get('hold_loads', {}).get('envelopes'):
        raise ValueError('hold_loads task requires hold_loads.envelopes')
    if 15 in selected:
        assessment = config.get('design_assessment')
        if not isinstance(assessment, dict) or any(
                not isinstance(assessment.get(key), dict) for key in ('eedi', 'cost')):
            raise ValueError('第 15 步需要 design_assessment.eedi 和 design_assessment.cost 设置。')
    if 14 in selected:
        performance = config.get('powering')
        if not isinstance(performance, dict) or any(not performance.get(key) for key in POWERING_CASE_KEYS):
            raise ValueError('机桨与续航任务需要指定压载、满载出港和到港工况。')
        available = {case['case_id'] for case in config['loading']['cases']}
        missing = [performance[key] for key in POWERING_CASE_KEYS if performance[key] not in available]
        if missing:
            raise ValueError('机桨与续航任务缺少装载工况：'+', '.join(dict.fromkeys(missing)))
    # Run the combined report after the selected calculations and drawings.
    return sorted(selected)


def run_case(path, force=False, tasks=None, loading_cases=None, optimize_operations=False):
    config, config_path = load_case(path)
    if tasks is not None:
        if not tasks or any(task not in TASKS for task in tasks):
            raise ValueError(f'Unknown task; choose from {list(TASKS)}')
        config['tasks'] = tasks
    if loading_cases is not None:
        loading = config.get('loading')
        if not loading:
            raise ValueError('该算例未配置装载工况。')
        available = {case['case_id']: case for case in loading['cases']}
        requested = list(dict.fromkeys(loading_cases))
        unknown = [ident for ident in requested if ident not in available]
        if unknown or not requested:
            invalid = ', '.join(unknown) or '空'
            raise ValueError(f'工况编号无效（{invalid}）。可选编号为 {", ".join(available)}')
        loading['cases'] = [available[ident] for ident in requested]
        partial_tasks = [task for task in config['tasks'] if task not in POWERING_TASKS]
        if tasks is None and partial_tasks and len(partial_tasks) < len(config['tasks']):
            performance = config.get('powering', {})
            if all(performance.get(key) for key in POWERING_CASE_KEYS) and any(
                    performance[key] not in requested for key in POWERING_CASE_KEYS):
                config['tasks'] = partial_tasks
                print('本次复算指定装载工况。机桨与续航及其后续任务需要三种指定工况。', flush=True)
    selected = selected_stages(config)
    enabled = optimize_operations or (tasks is None and loading_cases is None
                                      and config.get('operations', {}).get('enabled', False))
    if enabled and (loading_cases is not None or not set(range(1,17)).issubset(selected)):
        raise ValueError('自动配载需要完整任务与全部装载工况')
    if enabled:
        config.setdefault('operations', {})['enabled'] = True
    else:
        config.pop('operations', None)
    ctx = Context(config, config_path)
    run_stages(ctx, selected, config, config_path, force)
    if enabled:
        from fsgy_surf.workflow.operations import run_operations
        run_operations(ctx)
    return ctx


def run_stages(ctx, selected, config, config_path, force):
    ctx.result_root.mkdir(parents=True, exist_ok=True)
    record = ctx.result_root / 'run.json'
    # 旧交付包独立保存，失败或局部运行不再暴露为本次交付。
    pack = ctx.result_root/'交付成果'
    if pack.is_dir():
        previous = ctx.cache_root/'previous_delivery'
        previous.mkdir(parents=True, exist_ok=True)
        for item in pack.iterdir():
            if item.is_file() and item.suffix in ('.pdf','.dwg','.dxf') and item.name[:2].isdigit():
                item.replace(previous/item.name)
    save_json(record, dict(status='running', stages=[]))
    try:
        return compute_stages(ctx, selected, config, config_path, force)
    except Exception as error:
        # 将旧汇总和未完成阶段的结果移出本轮目录，保留已成功阶段供排查。
        history = ctx.cache_root/'failed_runs'/str(time.time_ns())
        history.mkdir(parents=True)
        for n in range(1,17):
            folder = ctx.result_root/STAGE_DIRS[n]
            if folder.is_dir() and n not in ctx.data:
                folder.rename(history/folder.name)
        combined = ctx.result_root/STAGE_DIRS[16]/'report_01_06.html'
        if combined.exists():
            combined.rename(history/combined.name)
        save_json(record, dict(status='failed', stages=ctx.run_records, error=str(error),
                               failed_stage=selected[len(ctx.run_records)] if len(ctx.run_records)<len(selected) else None))
        raise


def compute_stages(ctx, selected, config, config_path, force):
    ctx.force = force
    signatures = {}
    calculation = {1: fingerprint(ctx.data[1])} if 1 in ctx.data else {}
    winner = None
    common = fingerprint({str(p.relative_to(SOURCE)): digest(p)
                          for p in sorted((SOURCE / 'fsgy_surf').rglob('*.py'))})
    for number in selected:
        module = import_module(MODULES[number])
        files = code_files(number)
        signature_data = dict(common=common,
                              location=[str(ctx.cache_root), str(ctx.result_root)],
                              code={str(p.relative_to(SOURCE)): digest(p) for p in files},
                              config={k: config.get(k) for k in CONFIG_KEYS[number]},
                              dependencies={str(n): calculation[n] for n in ([1] if number == 3 else DEPENDENCIES[number])})
        if number == 3:
            # 仅在采用的尺度或实际分舱变化时重新建模。
            signature_data['config']['design'] = {
                key: config['design'].get(key) for key in ('method', 'target_dimensions')}
        elif number in (5, 13):
            signature_data['config']['lightweight'] = lightweight_value(config)
        elif number == 7:
            signature_data['config']['design'] = config['design'].get('target_parameters')
        elif number == 10:
            signature_data['config']['arrangement'] = config.get('drawings', {}).get('arrangement')
        if number == 1:
            signature_data['drawings'] = {role: digest(filename) for role, filename
                                         in config['mother_ship']['drawings'].items()}
        if number == 16:
            signature_data['dependencies'] = dict(signatures)
        calculation[number] = fingerprint({k:v for k,v in signature_data.items() if k!='location'})
        signature = fingerprint(signature_data)
        manifest_path = ctx.cache(number) / 'stage.json'
        old = read_json(manifest_path) if manifest_path.exists() else {}
        artifacts = old.get('artifacts', {})
        reusable = (not force and old.get('signature') == signature
                    and all(Path(p).is_file() and digest(p) == sha for p, sha in artifacts.items()))
        started = time.perf_counter()
        print(f'[{number:02d}] {"CACHE" if reusable else "RUN"} {module.__name__}', flush=True)
        if reusable:
            payload = old['data']
        else:
            # 这些阶段的输出没有绝对路径，可直接复用入选方案的浮态、稳性与载荷。
            payload = None
            if winner and number in (8,9,11,12):
                manifest = winner/'cache'/f'{number:02d}'/'stage.json'
                if manifest.is_file():
                    cached = read_json(manifest)
                    if cached.get('calculation') == calculation[number]:
                        source = winner/'results'/STAGE_DIRS[number]
                        files = {Path(k):v for k,v in cached['artifacts'].items()}
                        destinations = {source:ctx.output(number), manifest.parent:ctx.cache(number)}
                        if files and all(f.parent in destinations and f.is_file() and digest(f)==v
                                         for f,v in files.items()):
                            for f in files:
                                copyfile(f, destinations[f.parent]/f.name)
                            payload = cached['data']
                            reusable = True
                            print(f'[{number:02d}] 已复用入选方案复核结果', flush=True)
            if payload is None:
                payload = module.run(ctx)
            if number == 13:
                produced = [Path(path) for path in payload['artifact_files']]
            else:
                produced = [p for folder in (ctx.cache(number), ctx.output(number))
                            for p in folder.rglob('*') if p.is_file() and p != manifest_path
                            # 01—06 报告由 main.py 在各阶段结束后独立生成。
                            and not (number == 16 and p.name == 'report_01_06.html')]
            save_json(manifest_path, dict(signature=signature, calculation=calculation[number], data=payload,
                                         artifacts={str(p): digest(p) for p in produced}))
        signatures[number] = signature
        ctx.data[number] = payload
        if number == 1:
            calculation[1] = fingerprint(payload)
        if number == 2:
            module.apply_design(config, payload)
            if payload.get('reviews') and payload['chosen']:
                winner = ctx.cache_root/'candidates'/fingerprint(payload['chosen']['dimensions'])[:16]
        ctx.run_records.append(dict(stage=number, reused=reusable,
                                    elapsed_seconds=round(time.perf_counter() - started, 3)))
    save_json(ctx.result_root / 'run.json', dict(status='success', name=config.get('name', config_path.parent.name),
              config_file=str(config_path), stages=ctx.run_records,
              loading_cases=[case['case_id'] for case in ctx.data.get(7, {}).get('cases', [])],
              outputs={str(n): data for n, data in ctx.data.items() if n != 1}))
    print(f'Results: {ctx.result_root}', flush=True)
    return ctx
