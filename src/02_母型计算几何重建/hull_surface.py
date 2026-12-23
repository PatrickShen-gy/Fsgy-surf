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
