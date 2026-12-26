"""Closed tank solids from the two end sections of each proposed compartment."""
import numpy as np
from shapely.geometry import Polygon
from bonjean_calculation import MeshSlicer
import mesh_utils as mu


TANK_COLORS = {'ballast_water': '#5891b3', 'fuel_oil': '#bc9a56',
               'diesel_oil': '#b78458', 'fresh_water': '#70a9bc',
               'lubricating_oil': '#ad8bb4', 'service_liquid': '#799c83'}


def tank_mesh(start, end, aft_profile, fore_profile):
    varying = not np.array_equal(aft_profile, fore_profile)
    rings = []
    for x in (np.linspace(start, end, 17) if varying else (start, end)):
        t = (x-start)/(end-start)
        profile = aft_profile*(1-t)+fore_profile*t
        rings.append(np.column_stack((np.full(len(profile), x), profile)))
    v, f = mu.closed_loft(rings, center_fan=varying)
    return v, f


def add_tanks(components, specs, vertices, faces):
    if not specs:
        return
    hull = MeshSlicer(vertices, faces)
    parents = {part['id']: part for part in components}
    divided = [(part, MeshSlicer(part['vertices'], part['faces'])) for part in components
               if part['category'] in ('cargo', 'ballast', 'double_bottom')]
    tanks = []
    for spec in specs:
        start, end = map(float, spec['x_m'])
        port = np.asarray(spec['profile_m'], float)
        fore = np.asarray(spec.get('fore_profile_m', port), float)
        purpose = spec['purpose']
        positions = np.unique(np.r_[np.linspace(start, end, 13),
                                    vertices[(vertices[:, 0] > start) & (vertices[:, 0] < end), 0]])
        parent = parents[spec['parent']]
        if not parent['start_m'] <= start < end <= parent['end_m']:
            raise ValueError(f'{spec["id"]} 超出所属舱段纵向范围')
        for side, sign in (('P', 1), ('S', -1)) if spec.get('mirror') else (('', 1),):
            ident = spec['id'] + ('_' + side if side else '')
            aft_profile, fore_profile = port*[sign, 1], fore*[sign, 1]
            neighbors = [(b, slicer) for b, slicer in divided if start < b['end_m'] and b['start_m'] < end]
            for x in positions:
                t = (x-start)/(end-start)
                section = Polygon(aft_profile*(1-t)+fore_profile*t)
                if not section.is_valid or not hull.section(float(x)).buffer(1e-5).covers(section):
                    raise ValueError(f'{ident} 的剖面在 X={x:.3f} m 处超出船体或边界无效')
                for block, slicer in neighbors:
                    if block['start_m'] < x < block['end_m'] and section.intersection(slicer.section(float(x))).area > 1e-7:
                        raise ValueError(f'{ident} 与 {block["id"]} 的舱室几何重叠')
            for other_id, a, b, aft, forward in tanks:
                left, right = max(a, start), min(b, end)
                if left >= right:
                    continue
                for x in np.linspace(left, right, 9):
                    t, u = (x-start)/(end-start), (x-a)/(b-a)
                    section = Polygon(aft_profile*(1-t)+fore_profile*t)
                    if section.intersection(Polygon(aft*(1-u)+forward*u)).area > 1e-8:
                        raise ValueError(f'{ident} 与 {other_id} 的舱室几何重叠')
            tanks.append((ident, start, end, aft_profile, fore_profile))
            if side == 'S':
                v, f = port_vertices*[1, -1, 1], port_faces[:, ::-1]
            else:
                v, f = tank_mesh(start, end, aft_profile, fore_profile)
                port_vertices, port_faces = v, f
            components.append(dict(id=ident, name=spec['name']+{'P':'（左）','S':'（右）','':''}[side],
                                   category='tank', purpose=purpose, color=TANK_COLORS[purpose],
                                   vertices=v, faces=f, checks=mu.validate(v, f), start_m=start, end_m=end,
                                   source={'parent': spec['parent'], 'method': '两端截面直线放样'}))
