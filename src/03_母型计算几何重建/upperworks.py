"""Decks and bulwark surfaces reconstructed for the mother-ship drawings."""
import numpy as np
from scipy.interpolate import PchipInterpolator

from fair_hull import guide_points
from fsgy_surf.config.design import longitudinal_x


def interpolate(points, x):
    return np.column_stack([np.interp(x, points[:, 0], values) for values in points.T])


def side_edge(plan, profile):
    x = np.unique(np.r_[plan[:, 0], profile[:, 0]])
    return np.column_stack((x, PchipInterpolator(*plan.T)(x), PchipInterpolator(*profile.T)(x)))


def along_edge(edge, t):
    return interpolate(edge, edge[0, 0]+t*(edge[-1, 0]-edge[0, 0]))


def loft_boundaries(lower, upper):
    def fractions(edge):
        return (edge[:, 0]-edge[0, 0])/(edge[-1, 0]-edge[0, 0])

    t = np.unique(np.r_[fractions(lower), fractions(upper)].round(10))
    return along_edge(lower, t), along_edge(upper, t)


def build_part(ident, name, lower, upper, center_height=None):
    lower, upper = loft_boundaries(lower, upper)
    sides = np.stack((lower, upper), axis=1)
    mirror = np.array([1., -1., 1.])
    grids = [sides[:, ::-1], sides*mirror]
    end_edges = []
    center = np.column_stack((upper[:, 0], np.zeros(len(upper)), np.full(len(upper), upper[-1, 2])))
    if center_height is not None:
        center[:, 2] = center_height
        # 以原图的甲板中心线和舷边为端值，横向采用抛物线梁拱。
        beam_fraction = np.linspace(-1., 1., 9)
        roof = np.broadcast_to(center[:, None, :], (len(center), len(beam_fraction), 3)).copy()
        roof[:, :, 1] = upper[:, 1, None]*beam_fraction
        roof[:, :, 2] += (upper[:, 2]-center_height)[:, None]*beam_fraction**2
        grids.append(roof)
        for i, cap_sign in [(0, -1), (-1, 1)]:
            if upper[i, 1] <= 1e-8:
                continue
            floor_edge = np.linspace(lower[i]*mirror, lower[i], len(beam_fraction))
            cap = np.stack((floor_edge, roof[i]), axis=1)
            grids.append(cap if cap_sign > 0 else cap[::-1])
            end_edges.append(roof[i])

    vertices, faces, offset = [], [], 0
    for grid in grids:
        indices = np.arange(grid.shape[0]*grid.shape[1]).reshape(grid.shape[:2])+offset
        a, b, c, d = indices[:-1, :-1], indices[1:, :-1], indices[1:, 1:], indices[:-1, 1:]
        faces.extend([np.column_stack((a.ravel(), b.ravel(), c.ravel())),
                      np.column_stack((a.ravel(), c.ravel(), d.ravel()))])
        vertices.append(grid.reshape(-1, 3))
        offset += indices.size
    vertices, ids = np.unique(np.vstack(vertices).round(9), axis=0, return_inverse=True)
    faces = ids[np.vstack(faces)]
    triangles = vertices[faces]
    area2 = np.linalg.norm(np.cross(triangles[:, 1]-triangles[:, 0],
                                   triangles[:, 2]-triangles[:, 0]), axis=1)
    return dict(id=ident, name=name, category='upperworks',
                color='#71a4b9' if center_height is not None else '#92bacb',
                vertices=vertices, faces=faces[area2 > 1e-10],
                top_edge=upper, center_edge=center if center_height is not None else np.empty((0, 3)),
                side_ends=np.stack((lower[[0, -1]], upper[[0, -1]]), axis=1),
                transverse_edges=np.asarray(end_edges).reshape(-1, 9, 3))


def raised_parts(inputs, main_deck, source, target):
    """Use the paired profile and plan entities in the packaged lines drawing."""
    drawing = next(d for d in inputs['drawings'] if d['source']['name'] == inputs['hull_offsets']['source'])
    handles = ('3A284', '3A9C8', '3AA6C', '3AA22', '3A402', '3A38E',
               '3AA2A', '3C16E', '3C12A', '3B8D1', '3AA86')
    entities = {e['handle']: e for e in drawing['modelspace'] if e['type'] == 'POLYLINE'}
    if not all(h in entities for h in handles):
        return []

    stations = inputs['hull_offsets']['stations']
    curves = {h: guide_points(entities[h])/1000 for h in handles}
    x_ap = curves['3A284'][:, 0].min()-stations[0]['x_m']
    baseline = curves['3A9C8'][0, 1]
    plan_cl = curves['3A38E'][-1, 1]
    for h, points in curves.items():
        points -= [x_ap, plan_cl if h in ('3A402', '3A38E', '3B8D1') else baseline]
        order = points[:, 0].argsort(kind='stable')
        x, unique = np.unique(points[order, 0], return_index=True)
        curves[h] = points[order[unique]]

    aft_profile, fore_profile = curves['3C16E'], curves['3AA6C']
    aft_plan = curves['3B8D1']
    fore_plan, bulwark_plan = curves['3A402'], curves['3A38E']
    aft_center = curves['3C12A'][:, 1].mean()
    fore_center = curves['3AA22'][:, 1].mean()
    main_fore = curves['3AA86'][-1, 0]
    if not np.isclose(main_deck[0, 0], aft_profile[0, 0], atol=.004, rtol=0):
        return []

    def deck_segment(start, end):
        x = np.r_[start, main_deck[(main_deck[:, 0] > start) & (main_deck[:, 0] < end), 0], end]
        return interpolate(main_deck, x)

    aft_plan[[0, -1], 0] = aft_profile[[0, -1], 0]
    aft_top = side_edge(aft_plan, aft_profile)
    parts = [build_part('POOP_DECK', '艉楼', deck_segment(main_deck[0, 0], aft_top[-1, 0]),
                        aft_top, aft_center)]
    if not np.isclose(main_deck[-1, 0], main_fore, atol=.01, rtol=0):
        return [scale_part(part, source, target) for part in parts]

    table = np.array([(r['x_m'], r['cells']['forecastle_half_breadth']['values_m'][0])
                      for r in stations if r['cells']['forecastle_half_breadth']['values_m']])
    # 用 Z=18 m 水线补足艏楼甲板平面，按原表半宽校正并收至甲板艏端。
    x_start, x_end = fore_profile[[0, -1], 0]
    fore_plan[:, 0] = fore_plan[0, 0]+(fore_plan[:, 0]-fore_plan[0, 0])*(
        (x_end-fore_plan[0, 0])/(fore_plan[-1, 0]-fore_plan[0, 0]))
    fore_plan[-1] = [x_end, 0.]
    x_guide = fore_plan[:, 0]
    use = table[:, 0] >= x_guide[0]
    known = np.vstack([table[use], [x_end, 0.]])
    residual = known[:, 1]-np.interp(known[:, 0], x_guide, fore_plan[:, 1])
    x = np.unique(np.r_[x_guide, known[:, 0]])
    width = np.interp(x, x_guide, fore_plan[:, 1])+np.interp(x, known[:, 0], residual)
    edge_gap = np.interp(table[0, 0], bulwark_plan[:, 0], bulwark_plan[:, 1])-table[0, 1]
    start_width = np.interp(x_start, bulwark_plan[:, 0], bulwark_plan[:, 1])-edge_gap
    fore_plan = np.vstack(([x_start, start_width], table[~use], np.column_stack((x, width))))
    fore_top = side_edge(fore_plan, fore_profile)
    parts.append(build_part('FORECASTLE', '艏楼', deck_segment(x_start, main_deck[-1, 0]),
                            fore_top, fore_center))

    profile = curves['3AA2A']
    x = np.unique(np.r_[x_start, profile[profile[:, 0] > x_start+1e-5, 0], bulwark_plan[bulwark_plan[:, 0] > x_start, 0]])
    hull_tip = curves['3A9C8'][-1, 0]
    x = np.r_[x[x < hull_tip-1e-5], hull_tip]
    bulwark_top = np.column_stack((x, np.interp(x, *bulwark_plan.T), np.interp(x, *profile.T)))
    bulwark_top[-1, 1:] = [0., curves['3A9C8'][-1, 1]]
    parts.append(build_part('BOW_BULWARK', '艏部舷墙', fore_top, bulwark_top))
    return [scale_part(part, source, target) for part in parts]


def scale_part(part, source, target):
    for key in ('vertices', 'top_edge', 'center_edge', 'side_ends', 'transverse_edges'):
        values = part[key]
        values[..., 0] = longitudinal_x(values[..., 0], source, target)
        values[..., 1] *= target['beam_m']/source['beam_m']
        values[..., 2] *= target['depth_m']/source['depth_m']
    return part
