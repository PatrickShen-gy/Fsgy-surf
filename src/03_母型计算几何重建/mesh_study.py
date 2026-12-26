"""外板单元质量和同一设计吃水下的网格收敛性。"""
from types import SimpleNamespace

import numpy as np

from fsgy_surf.io.files import write_csv
from hydrostatics_calculation import HydrostaticCalculator
import mesh_utils as mu


def quality(vertices, faces):
    tri = vertices[faces]
    edge = np.roll(tri, -1, axis=1)-tri
    sides = np.sort(np.linalg.norm(edge, axis=2), axis=1)
    area2 = np.linalg.norm(np.cross(edge[:, 0], edge[:, 1]), axis=1)
    # 最小角由两条较长边夹成，取值不超过 60°。
    angle = np.degrees(np.arcsin(np.clip(area2/(sides[:, 1]*sides[:, 2]), 0., 1.)))
    ratio = sides[:, 2]/sides[:, 0]
    worst = int(angle.argmin())
    return dict(faces=len(faces), min_angle_deg=float(angle[worst]),
                p05_angle_deg=float(np.percentile(angle, 5)), below_10_deg=int((angle < 10).sum()),
                max_edge_ratio=float(ratio.max()), p95_edge_ratio=float(np.percentile(ratio, 95)),
                worst_center_m=tri[worst].mean(axis=0).tolist()), angle


def reference_kernel(base, vertices, dims, env):
    plates = set(map(tuple, base.plate_faces))
    mask = np.array([tuple(f) in plates for f in base.hydro_faces])
    kernel = HydrostaticCalculator(vertices, base.hydro_faces, mask, lbp=dims['lbp_m'],
                                  beam=dims['beam_m'], xref=dims['lbp_m']/2,
                                  rho=env['water_density_t_m3'],
                                  shell_thickness=env['hydro_shell_thickness_mm']/1000)
    return kernel


def reference_point(base, vertices, dims, env):
    result = reference_kernel(base, vertices, dims, env).evaluate(dims['design_draft_m'])
    return {key: result[key] for key in ('draft_m', 'DISP', 'VOLM', 'CB', 'LCB', 'VCB', 'KMT', 'WSA',
                                         'WLA', 'waterplane_IT_m4', 'waterplane_IL_m4', 'TCP')}


def fit_sections(base, dims, yz_scale):
    """给定设计吃水下的型排水体积和一阶矩，反算前、后体的纵向移站量。"""
    from fsgy_surf.config.design import longitudinal_x
    cb, lcb = base.targets
    length = dims['lbp_m']
    draft = dims['design_draft_m']
    volume = cb*length*dims['beam_m']*draft if cb else None
    source = base.source
    shape = source['shape'].copy()
    reference = dict(source, shape=shape)
    points = base.outer.copy()
    points[:, 1:] *= yz_scale
    shape.update(fore_shift_m=0., aft_shift_m=0.)
    points[:, 0] = longitudinal_x(base.outer[:, 0], reference, dims)
    if base.bulb is not None:
        base.bulb.apply(base.outer, points, base.rings[-1][0, 0], source, dims)

    inside = (base.outer[:, 0] >= 0) & (base.outer[:, 0] < source['lbp_m'])

    def residual(shifts):
        shape.update(fore_shift_m=float(shifts[0]), aft_shift_m=float(shifts[1]))
        # 移站只影响垂线之间的 X，球艏垂线外的拟合点保持不动。
        points[inside, 0] = longitudinal_x(base.outer[inside, 0], reference, dims)
        calc = HydrostaticCalculator(points, base.hydro_faces, lbp=length, beam=dims['beam_m'],
                                     xref=length/2, shell_thickness=0.)
        row = calc.evaluate(draft)
        required = volume
        if base.target_cp:
            from bonjean_calculation import MeshSlicer, submerged_properties
            section = MeshSlicer(points, base.hydro_faces).section(length/2)
            required = base.target_cp*length*submerged_properties(section, draft)['area_m2']
        return np.array([row['VOLM']/required-1, (row['LCB']-lcb)/length])

    shifts = np.zeros(2)
    error = residual(shifts)
    for _ in range(5):
        if np.max(np.abs(error)) < 1e-8:
            source['shape'].update(shape)
            return
        step = length*1e-5
        jacobian = np.column_stack([(residual(shifts+dx)-error)/step for dx in np.eye(2)*step])
        if np.linalg.matrix_rank(jacobian) < 2:
            break
        shifts -= np.linalg.solve(jacobian, error)
        error = residual(shifts)
    raise ValueError('前后体移站未能同时满足设计吃水下的 Cb 和 LCB，请调整目标。')


def frozen_mesh(settings, shape):
    # 收敛试验与出图沿用设计网格反求的移站量，避免重拟合掩盖离散误差。
    opts = {k:v for k,v in settings.items() if k not in ('target_cb', 'target_cp', 'target_lcb_m')}
    opts.update(shape)
    return opts


def convergence(ctx, target, base, point, prepare, transform):
    settings = frozen_mesh(ctx.config['mesh'], base.source.get('shape', {}))
    from stability_calculation import RollHydrostatics
    # 各级采用同一假想重量与重心，以隔离网格变化对 GM 和 GZ 的影响。
    kg = ctx.config['mesh'].get('study_kg_m', target['depth_m']/2)
    load = dict(mass_t=point['DISP'], LCG_m=point['LCB'], TCG_m=0., KG_m=kg)
    rows = []
    for label, factor in [('粗', .5), ('中', .75), ('设计', 1.), ('细', 1.5)]:
        opts = dict(settings, samples=max(16, round((settings['samples']-1)*factor)+1),
                    subdivisions=max(1, round(settings['subdivisions']*factor)),
                    chord_tolerance_mm=settings['chord_tolerance_mm']/factor**2)
        if factor == 1.:
            model, values = base, point
            vertices = transform(base, target)[0]
        else:
            trial = SimpleNamespace(config=dict(ctx.config, mesh=opts), data=ctx.data)
            model = prepare(trial, target, inputs=base.inputs)
            vertices = transform(model, target)[0]
            mu.validate(vertices, model.hydro_faces)
            values = reference_point(model, vertices, target, ctx.config['environment'])
        kernel = reference_kernel(model, vertices, target, ctx.config['environment'])
        roll = RollHydrostatics(kernel)
        pose = roll.solve_pose(load, 15.)
        if not pose['numerical_converged']:
            raise ValueError(f'{label}网格横倾 15° 自由纵倾求解未收敛。')
        trimmed = kernel.evaluate(target['design_draft_m'], trim=1.)
        row = dict(kg_m=kg, gm_m=values['KMT']-kg, gz15_m=pose['GZ_signed_fixed_m'],
                   trim1_disp_t=trimmed['DISP'], trim1_lcb_m=trimmed['LCB'], level=label, samples=opts['samples'], subdivisions=opts['subdivisions'],
                   tolerance_mm=opts['chord_tolerance_mm'] if opts['loft_method'] != 'linear' else None,
                   faces=len(model.hydro_faces), **values)
        rows.append(row)
    for row in rows:
        for key in ('gm_m', 'gz15_m', 'trim1_disp_t', 'trim1_lcb_m', 'LCB'):
            row['delta_'+key] = row[key]-rows[-1][key]
        row['delta_disp_t'] = row['DISP']-rows[-1]['DISP']
        row['equivalent_mm'] = 10*row['delta_disp_t']/rows[-1]['TCP']
    write_csv(ctx.output(3)/'mesh_convergence.csv', rows)
    return rows


def section_curve(vertices, faces, dims, point, out):
    """分段高斯积分覆盖垂线外的浸水部分，体积按型表面比较。"""
    from bonjean_calculation import MeshSlicer, submerged_properties
    slicer = MeshSlicer(vertices, faces)
    length = dims['lbp_m']
    draft = dims['design_draft_m']
    def area(x):
        return submerged_properties(slicer.section(float(x)), draft)['area_m2']

    mid = area(length/2)
    nodes, weights = np.polynomial.legendre.leggauss(3)
    bounds = np.linspace(*slicer.end_stations, 41)
    step = bounds[1]-bounds[0]
    x = (bounds[:-1,None]+(nodes+1)*step/2).ravel()
    areas = np.array([area(v) for v in x])
    contributions = areas*np.tile(weights,len(bounds)-1)*step/2
    volume = float(contributions.sum())
    lcb = float(contributions@x/volume)
    rows = [dict(x_m=float(v), station=float(20*v/length), area_m2=float(a),
                 relative_area=float(a/mid)) for v,a in zip(x,areas)]
    write_csv(out/'section_area_curve.csv', rows)
    return dict(points=rows, cm=mid/(dims['beam_m']*draft), cp=point['VOLM']/(length*mid),
                volume_m3=volume, lcb_m=lcb, volume_error_pct=100*(volume/point['VOLM']-1),
                lcb_error_mm=1000*(lcb-point['LCB']))
