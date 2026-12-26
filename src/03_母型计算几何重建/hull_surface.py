"""Evaluable mother-hull patches, independent of the triangle mesh density."""
import numpy as np
from scipy.interpolate import PchipInterpolator

from fair_hull import fair_rings


def mirror_ring(half):
    return np.vstack((half, half[:0:-1] * [1., -1., 1.]))


class SectionPatch:
    """Single-side hull between stations, with x in m and v from keel to deck."""

    def __init__(self, sections):
        self.sections = sections
        self.stations = np.array([section['x_m'] for section in sections])
        self.profiles = [PchipInterpolator(section['v'], section['yz_m'], axis=0)
                         for section in sections]

    def rings_at_stations(self, v):
        return [mirror_ring(np.column_stack((np.full(len(v), x), profile(v))))
                for x, profile in zip(self.stations, self.profiles)]

    def points(self, x, v):
        """Evaluate the half hull on the Cartesian product of x and v."""
        x, v = np.atleast_1d(x), np.atleast_1d(v)
        yz = PchipInterpolator(self.stations, [profile(v) for profile in self.profiles], axis=0)(x)
        return np.concatenate((np.broadcast_to(x[:, None, None], yz.shape[:-1]+(1,)), yz), axis=2)

    def mesh_rows(self, v, subdivisions, tolerance):
        return fair_rings(self.rings_at_stations(v), subdivisions, tolerance)


class BowPatch:
    """Single-side forebody from the last full section to the DXF stem."""

    def __init__(self, body, stem, waterlines):
        self.join_x = body.stations[-1]
        self.join = body.profiles[-1]
        self.stem = stem
        self.waterlines = waterlines
        self.levels = np.array([level for level, _, _ in waterlines])
        self.waterline_curves = [PchipInterpolator(x, y) for _, x, y in waterlines]
        self.join_width = PchipInterpolator(self.levels, [curve(self.join_x) for curve in self.waterline_curves])
        self.deck_z = float(self.join(1.)[1])
        yz = np.asarray(body.sections[-1]['yz_m'])
        self.flat_width = yz[np.isclose(yz[:, 1], yz[0, 1]), 0].max()

    def points(self, u, v):
        """Evaluate paired u, v values on the single-side bow."""
        v = np.atleast_1d(v)
        wall = self.join(v)
        y0, z0 = wall.T
        u = np.broadcast_to(u, v.shape)
        if np.all(u == 0.):
            return np.column_stack((np.full(len(v), self.join_x), wall))
        # 在艏中线展开平底上的点，使每个顶点有独立的高度。
        z_tip = (.88*z0/self.deck_z+.12*v)*self.levels[-1]
        z = (1-u)*z0+u*z_tip
        x = self.join_x+u*(self.stem(z)-self.join_x)
        if np.all(u == 1.):
            return np.column_stack((x, np.zeros_like(z), z))

        # 水线的纵向位置按各自的艏端归一化，再在高度方向插值半宽。
        guide_y = [curve(self.join_x+u*(xp[-1]-self.join_x))
                   for (_, xp, _), curve in zip(self.waterlines, self.waterline_curves)]
        fit = PchipInterpolator(self.levels, guide_y, axis=0)
        interval = np.searchsorted(self.levels[1:-1], z, side='right')
        # 每一列对应一个采样点，使用该点所在水线区间的多项式。
        dz = z-self.levels[interval]
        cubic, quadratic, linear, constant = fit.c[:, interval, np.arange(len(v))]
        y = ((cubic*dz+quadratic)*dz+linear)*dz+constant
        at_join = self.join_width(z0)
        if self.flat_width > 0.:
            flat = np.isclose(z0, 0.)
            section_factor = np.minimum(y0[flat]/self.flat_width, 1.)
            y[flat] *= section_factor
            at_join[flat] *= section_factor
        blend = np.minimum(3*u, 1.)
        blend = blend*blend*(3-2*blend)
        # 逐渐消除接合剖面与参考水线的初始半宽差，艏端保留水线拟合值。
        y = np.maximum(0., y+(1-blend)*(y0-at_join))
        y[(v == 0.) | (u == 1.)] = 0.
        return np.column_stack((x, y, z))

    def mesh_rows(self, v, subdivisions):
        u = np.linspace(0., 1., max(12, 2*subdivisions)+1)[1:]
        height = self.join(v)[:, 1]
        # 艏柱和球艏前缘加密，靠近基线的平底维持原站距。
        weight = np.clip(height/1.5, 0., 1.)
        weight = weight*weight*(3-2*weight)
        return [mirror_ring(self.points(row+weight*(1-(1-row)**2-row), v)) for row in u]

    def as_dict(self):
        return dict(stem=dict(z_m=self.stem.x.tolist(), x_m=self.stem(self.stem.x).tolist()),
                    waterlines=[dict(z_m=z, x_m=x.tolist(), y_m=y.tolist())
                                for z, x, y in self.waterlines])


def load_patches(data):
    """Recreate the fitted patches from the geometry-stage surface file."""
    body = SectionPatch(data['body_sections'])
    bow = data['bow']
    stem = PchipInterpolator(bow['stem']['z_m'], bow['stem']['x_m'])
    waterlines = [(line['z_m'], np.asarray(line['x_m']), np.asarray(line['y_m']))
                  for line in bow['waterlines']]
    return body, BowPatch(body, stem, waterlines)


def refine_axis(seed, evaluate, tolerance, passes=5):
    """沿一组共用参数线测量试探点至弦段的距离，保持各环节点对应。"""
    nodes = np.asarray(seed)
    for _ in range(passes):
        ends = evaluate(nodes)
        a, b = ends[:-1], ends[1:]
        edge = b-a
        norm2 = np.maximum(np.sum(edge*edge, axis=-1), 1e-24)
        error = np.zeros(len(a))
        for fraction in (.25, .5, .75):
            q = evaluate(nodes[:-1]+fraction*np.diff(nodes))-a
            t = np.clip(np.sum(q*edge, axis=-1)/norm2, 0., 1.)
            distance = np.linalg.norm(q-t[..., None]*edge, axis=-1)
            error = np.maximum(error, distance.max(axis=1))
        split = error > tolerance
        if not split.any():
            break
        nodes = np.sort(np.r_[nodes, ((nodes[1:]+nodes[:-1])/2)[split]])
    return nodes


def adaptive_rows(body, fore, samples, subdivisions, tolerance, waterline=None):
    """横剖面、主船体纵向和艏部独立加密，接合剖面共用同一圈顶点。"""
    def profiles(v):
        sections = [profile(v) for profile in body.profiles]
        sections += [fore.points(u, v)[:, 1:] for u in (.25, .5, .75, 1.)]
        return np.stack(sections, axis=1)

    v = refine_axis(np.linspace(0., 1., samples), profiles, tolerance)
    if waterline is not None:
        # 用中横剖面定位底部转舭区，按各型站的水线交点增插共用参数线。
        sections = profiles(v)
        heights = sections[:, :, -1]
        near = np.any((heights[:-1]-waterline)*(heights[1:]-waterline) <= 0, axis=1)
        edges = np.diff(sections[:, len(body.profiles)//2, :], axis=0)
        slope = np.abs(edges[:, -1])/np.maximum(np.linalg.norm(edges, axis=1), 1e-12)
        bilge = (slope>.08) & (slope<.995) & (heights[:-1,len(body.profiles)//2]<waterline)
        v = np.sort(np.r_[v, ((v[:-1]+v[1:])/2)[near | bilge]])
    stations = body.stations
    profiles_yz = np.stack([profile(v) for profile in body.profiles])
    # 弦差无法约束平直区的长细比。按相邻站的典型横向边长补充分段。
    pitch = np.median(np.linalg.norm(np.diff(profiles_yz, axis=1), axis=2), axis=1)
    step = 4*np.minimum(pitch[:-1], pitch[1:])
    counts = np.maximum(subdivisions, np.ceil(np.diff(stations)/step).astype(int))
    seed = np.concatenate([np.linspace(a, b, n, endpoint=False)
                           for a, b, n in zip(stations, stations[1:], counts)]+[stations[-1:]])
    yz = PchipInterpolator(stations, profiles_yz, axis=0)

    def hull(x):
        return np.concatenate((np.broadcast_to(x[:, None, None], (len(x), len(v), 1)), yz(x)), axis=2)

    def bow(u):
        points = fore.points(np.repeat(u, len(v)), np.tile(v, len(u)))
        return points.reshape(len(u), len(v), 3)

    if waterline is not None:
        mid = (seed[:-1]+seed[1:])/2
        span = (mid-seed[0])/(seed[-1]-seed[0])
        seed = np.sort(np.r_[seed, mid[(span<.15) | (span>.85)]])
    x = refine_axis(seed, hull, tolerance)
    u = refine_axis(np.linspace(0., 1., max(12, 2*subdivisions)+1), bow, tolerance)
    # 艏柱附近的密集参数线向平底逐渐过渡为等距分布，避免薄壳内移时单元翻转。
    height = np.clip(fore.join(v)[:, 1]/1.5, 0., 1.)
    weight = height**2*(3-2*height)
    regular = np.linspace(0., 1., len(u))
    bow_rows = []
    spread = np.clip((samples-1)/110-1, 0., 4.)
    for a, b in zip(regular[1:], u[1:]):
        # 艏柱基线处参数线汇聚，仅重分布曲面参数，保持艏柱轮廓。
        tip_v = v + a**2*spread*v*(1-v)**32
        bow_rows.append(mirror_ring(fore.points(a+(b-a)*weight, tip_v)))
    return [mirror_ring(row) for row in hull(x)], bow_rows
