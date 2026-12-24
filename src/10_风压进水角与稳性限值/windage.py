"""将船体及总布置的投影并集裁剪到工况水线以上。"""
import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from arrangement_layout import arrangement_data


def projected_mesh(vertices, faces):
    # 船体侧投影用三角形并集，保留艏艉外伸及甲板边线。
    triangles = np.round(vertices[faces][:, :, [0, 2]], 6)
    a, b = triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0]
    use = np.abs(a[:, 0]*b[:, 1]-a[:, 1]*b[:, 0]) > 1e-9
    # 左右舷和共面三角形在侧投影中可能重合。
    triangles = triangles[use]
    order = np.lexsort((triangles[:, :, 1], triangles[:, :, 0]), axis=1)
    triangles = np.unique(np.take_along_axis(triangles, order[:, :, None], axis=1), axis=0)
    return unary_union([Polygon(t) for t in triangles])


def build_profile(ctx, settings):
    mesh = ctx.geometry()
    outer = projected_mesh(mesh['outer_vertices'], mesh['hydro_faces'])
    components = [outer]
    geometry = ctx.data[3]
    if geometry.get('upperworks_file'):
        data = ctx.arrays(geometry['upperworks_file'])
        for part in geometry['upperworks']:
            ident = part['id']
            components.append(projected_mesh(data[ident+'_vertices'], data[ident+'_faces']))
    for x0, x1, z0, z1 in settings.get('deckhouse_boxes_m', []):
        if not x0 < x1 or not z0 < z1:
            raise ValueError('deckhouse_boxes_m 采用 [艉端 x, 艏端 x, 底部 z, 顶部 z]。')
        components.append(box(x0, z0, x1, z1))
    spec = ctx.config.get('drawings', {}).get('arrangement')
    if spec:
        arrangement = arrangement_data(ctx, spec)
        deck = mesh['deck_edge']
        for hatch in arrangement['hatches']:
            x0, x1 = hatch['x_m']
            xs = np.r_[x0, deck[(deck[:, 0] > x0) & (deck[:, 0] < x1), 0], x1]
            zs = np.interp(xs, deck[:, 0], deck[:, 2])
            ends = np.column_stack((xs, zs))
            top = ends + [0., hatch['coaming_m']]
            components.append(Polygon(np.vstack((ends, top[::-1]))))
        if crane := settings.get('stowed_crane'):
            for item in arrangement['cranes']:
                x = item['x_m']
                deck_z = float(np.interp(x, deck[:, 0], deck[:, 2]))
                top_z = deck_z + crane['height_m']
                w, span = crane['pedestal_width_m']/2, crane['boom_span_m']/2
                components.extend((box(x-w, deck_z, x+w, top_z),
                                   box(x-span, top_z-crane['boom_height_m'], x+span, top_z)))
    if components[1:]:
        return unary_union(components)
    return outer


def projected_windage(profile, draft, trim, lbp):
    left, _, right, top = profile.bounds
    slope = trim/lbp
    water = draft + slope*(np.array([left, right])-lbp/2)
    ceiling = max(top, water.max()) + 1.
    exposed = profile.intersection(Polygon([(left, water[0]), (right, water[1]),
                                            (right, ceiling), (left, ceiling)]))
    area = exposed.area
    if area <= 0:
        raise ValueError('工况水线以上的受风投影面积须为正。')
    cg = exposed.centroid
    lever = cg.y - draft/2
    return dict(area_m2=area, CGX_m=cg.x, CGZ_m=cg.y, lever_m=lever, moment_m3=area*lever,
                draft_m=draft, trim_m=trim, extrapolated=False,
                method='船侧投影并集按实际纵倾水线裁切，水下受力中心取平均吃水的一半')


def tabulated_windage(draft, rows):
    """沿用用户提供的平浮受风数据表。"""
    x = np.asarray([r['T_m'] for r in rows], float)
    if len(x) < 2 or np.any(np.diff(x) <= 0):
        raise ValueError('weather.wind_profile 至少需要两行按吃水递增的受风数据。')
    def interpolate(values):
        if draft < x[0]:
            return float(values[0] + (draft-x[0])*(values[1]-values[0])/(x[1]-x[0]))
        if draft > x[-1]:
            return float(values[-1] + (draft-x[-1])*(values[-1]-values[-2])/(x[-1]-x[-2]))
        return float(np.interp(draft, x, values))

    result = {field: interpolate([row[field] for row in rows]) for field in ('area_m2', 'CGZ_m')}
    moments = [r.get('moment_m3', r['area_m2']*(r['CGZ_m']-r['T_m']/2)) for r in rows]
    moment = interpolate(moments)
    if result['area_m2'] <= 0 or moment <= 0:
        raise ValueError('风压表计算的受风面积和受风面积矩须为正。')
    return dict(**result, moment_m3=moment, lever_m=moment/result['area_m2'], draft_m=draft,
                extrapolated=bool(draft < x[0] or draft > x[-1]), method='输入的平浮风压表线性插值')
