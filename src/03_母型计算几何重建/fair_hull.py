"""Shape-preserving lofting and the bow guides in the mother lines DXF."""
from itertools import pairwise

import numpy as np
from scipy.interpolate import PchipInterpolator

import mesh_utils as mu


# 此表记录配套母型图中的艏水线实体及其高度，单位 m。
BOW_WATERLINES = (
    (0., '3A358'), (1., '3A950'), (2., '3A8F1'), (3., '3A89E'),
    (4., '3A847'), (5., '3A7C3'), (6., '3A73E'), (7., '3A6B8'),
    (8., '3A63B'), (9., '3A5F3'), (9.83, '3CA9E'), (10.27, '3CAA8'),
    (11., '3A5B5'), (12., '3A576'), (13., '3A539'), (14., '3A4F8'),
    (15.1, '3CAA0'),
)


def guide_points(entity):
    if entity['type'] == 'POLYLINE':
        return np.asarray([v['location'][:2] for v in entity['vertices']])
    from ezdxf.math import BSpline
    curve = BSpline(entity['control_points'], order=entity['dxf']['degree']+1,
                    knots=entity['knots'], weights=entity['weights'] or None)
    return np.asarray([(p.x, p.y) for p in curve.flattening(1., 8)])


def bow_guides(inputs, loa_m):
    """Read and register the connected centre profile and plan-view waterlines."""
    drawing = next(d for d in inputs['drawings'] if d['source']['name'] == inputs['hull_offsets']['source'])
    entities = {e['handle']: e for e in drawing['modelspace']
                if e['type'] in ('POLYLINE', 'SPLINE')}
    handles = {handle for _, handle in BOW_WATERLINES} | {'3A284', '3A9C8'}
    if not handles <= entities.keys():
        return None
    if any(entities[key]['layer'] != 'sta' for key in ('3A284', '3A9C8')):
        return None
    stations = inputs['hull_offsets']['stations']
    aft, stem = (guide_points(entities[key]) / 1000 for key in ('3A284', '3A9C8'))
    ap = aft[:, 0].min()-stations[0]['x_m']
    stem -= [ap, stem[0, 1]]
    # 艏中纵剖的首个短平段与基线重合，保留它的前端作为水线终点。
    z = np.maximum.accumulate(stem[:, 1])
    levels, last = np.unique(z[::-1], return_index=True)
    stem_x = PchipInterpolator(levels, stem[::-1, 0][last])
    plan_cl = guide_points(entities['3A358'])[-1, 1]/1000
    waterlines = []
    raw_waterlines = []
    for level, handle in BOW_WATERLINES:
        points = guide_points(entities[handle])/1000 - [ap, plan_cl]
        # 两个视图的零位存在亚毫米差异；宽度以各水线末端的中线为零。
        x, indices = np.unique(np.maximum.accumulate(points[:, 0]), return_index=True)
        y = np.maximum(0., points[indices, 1]-points[-1, 1])
        if abs(x[-1]-stem_x(level)) > .04 or abs(points[-1, 1]) > .003:
            return None
        waterlines.append((level, x, y))
        raw_waterlines.append((level, points[:, 0], points[:, 1]-points[-1, 1]))
    if abs(stem[:, 0].max()-stations[0]['x_m']-loa_m) > .04:
        return None
    return stem_x, waterlines, raw_waterlines


def fair_rings(sections, subdivisions, tolerance):
    """Interpolate corresponding points and refine intervals by chord deviation."""
    x = np.asarray([r[0, 0] for r in sections])
    yz = np.asarray(sections)[:, :, 1:]
    curve = PchipInterpolator(x, yz, axis=0)
    seed = np.concatenate([np.linspace(a, b, subdivisions, endpoint=False) for a, b in pairwise(x)]
                          + [x[-1:]])
    for _ in range(4):
        middle = (seed[:-1]+seed[1:])/2
        points = curve(seed)
        error = np.linalg.norm(curve(middle)-(points[:-1]+points[1:])/2, axis=2).max(axis=1)
        refine = middle[error > tolerance]
        if not len(refine):
            break
        seed = np.sort(np.r_[seed, refine])
    return [np.column_stack([np.full(len(row), station), row]) for station, row in zip(seed, curve(seed))]


def bow_rows(join, guides, subdivisions):
    """Build a bow patch from a full section to the shared centreline seam."""
    stem_x, waterlines, _ = guides
    wall = join[:(len(join)+1)//2]
    start = wall[0, 0]
    z0 = wall[:, 2]
    levels = np.asarray([level for level, _, _ in waterlines])
    target_z = .88*z0+.12*np.linspace(0., z0[-1], len(z0))
    target_z *= levels[-1]/target_z[-1]
    # 保留平底横向分布；其他点的半宽由原图水线随高度插值。
    flat = np.isclose(z0, z0[0])
    flat_fraction = np.ones_like(z0)
    flat_fraction[flat] = wall[flat, 1]/wall[flat, 1].max() if flat.sum() > 1 else 1.
    fractions = np.linspace(0., 1., max(12, 2*subdivisions)+1)
    rows = []
    for r in fractions[1:]:
        z = (1-r)*z0+r*target_z
        x = start+r*(stem_x(z)-start)
        guide_y = [np.interp(start+r*(xp[-1]-start), xp, yp) for _, xp, yp in waterlines]
        y = PchipInterpolator(levels, guide_y)(z)*flat_fraction
        blend = min(3*r, 1.)
        blend = blend*blend*(3-2*blend)
        y = np.maximum(0., (1-blend)*wall[:, 1]*(1-r)+blend*y)
        y[0] = 0.
        if r == 1.:
            y[:] = 0.
        half = np.column_stack([x, y, z])
        rows.append(np.vstack([half, half[:0:-1]*[1., -1., 1.]]))
    return rows


def loft_to_stem(rings, bow):
    """Join the triangles to a centreline edge shared by port and starboard."""
    vertices, faces = mu.closed_loft(rings)
    count = len(rings[0])
    half_count = (count+1)//2
    join_index = len(vertices)-count
    faces = faces[~np.all(faces >= join_index, axis=1)]
    bridge = []
    deck = []
    for i, _ in enumerate(bow):
        a = join_index+i*count+np.arange(count)
        b = a+count
        if i == len(bow)-1:
            b[half_count:] = b[1:half_count][::-1]
        for j in range(count):
            k = (j+1) % count
            for tri in ((a[j], a[k], b[k]), (a[j], b[k], b[j])):
                if len(set(tri)) == 3:
                    if j == half_count-1:
                        deck.append(len(bridge))
                    bridge.append(tri)
    vertices = np.vstack([vertices, *bow[:-1], bow[-1][:half_count]])
    mask = np.ones(len(faces)+len(bridge), dtype=bool)
    for i in range(len(rings)-1):
        first = 2*(i*count+half_count-1)
        mask[first:first+2] = False
    mask[len(faces)+np.asarray(deck)] = False
    faces = np.vstack([faces, bridge])
    return vertices, faces, faces[mask]


def forepeak_mesh(rings, x, vertices, faces):
    """Use the same bow triangles and close the compartment at its aft plane."""
    xs = np.asarray([r[0, 0] for r in rings])
    index = np.searchsorted(xs, x, side='right')
    a, b = rings[index-1:index+1]
    ring = a+(b-a)*(x-a[0, 0])/(b[0, 0]-a[0, 0])
    count = len(ring)
    _, start_faces = mu.closed_loft([ring, b])
    start_faces = start_faces[~np.all(start_faces >= count, axis=1)]
    offset = index*count
    rest = faces[np.all(faces >= offset, axis=1)]-offset+count
    return np.vstack([ring, vertices[offset:]]), np.vstack([start_faces, rest])
