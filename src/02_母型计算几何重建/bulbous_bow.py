"""Separable fifth-degree model of the forward bulb surface."""
from dataclasses import dataclass

import numpy as np
from numpy.polynomial.polynomial import polyval, polyvander
from scipy.optimize import least_squares


@dataclass
class BulbPolynomial:
    alpha: np.ndarray
    beta: np.ndarray

    def evaluate(self, x, y):
        return polyval(x, self.alpha) * polyval(y, self.beta)

    def scaled(self, length, beam, draft):
        powers = np.arange(6)
        return BulbPolynomial(self.alpha / beam**powers, length * self.beta / draft**powers)

    def coefficients(self):
        return dict(alpha=self.alpha.tolist(), beta=self.beta.tolist())


def fit_product(x, y, z):
    """Fit longitudinal offsets in metres, with F(0)=1 and F symmetric."""
    x, y, z = (np.asarray(values, dtype=float) for values in (x, y, z))
    a, b = np.max(np.abs(x)), np.max(np.abs(y))
    if not a or not b:
        raise ValueError('球鼻艏型值需要同时覆盖横向和垂向。')
    px = polyvander(x / a, 4)[:, [2, 4]]
    py = polyvander(y / b, 5)

    def residual(values):
        return (1 + px @ values[:2]) * (py @ values[2:]) - z

    def jacobian(values):
        return np.column_stack((px * (py @ values[2:])[:, None],
                                py * (1 + px @ values[:2])[:, None]))

    beta_start = np.linalg.lstsq(py, z, rcond=None)[0]
    fit = least_squares(residual, np.r_[0., 0., beta_start], jac=jacobian, method='lm',
                        ftol=1e-12, xtol=1e-12, gtol=1e-12)
    if not fit.success or np.linalg.matrix_rank(fit.jac) < 8:
        raise ValueError('球鼻艏型值不足以确定两组多项式系数。')
    alpha = np.zeros(6)
    alpha[0] = 1.
    alpha[[2, 4]] = fit.x[:2] / a**np.array([2, 4])
    return BulbPolynomial(alpha, fit.x[2:] / b**np.arange(6))


def forward_stations(widths, stations, half_widths):
    """Intersect a DXF waterline with fixed half-widths and take the forward branch."""
    left, right = half_widths[:-1], half_widths[1:]
    result = []
    for width in widths:
        hits = (np.minimum(left, right) <= width) & (width <= np.maximum(left, right))
        if not hits.any():
            raise ValueError(f'母型水线缺少半宽为 {width:.6f} m 的有效交点。')
        delta = right[hits] - left[hits]
        fraction = np.divide(width - left[hits], delta, out=np.zeros_like(delta), where=delta != 0)
        start, end = stations[:-1][hits], stations[1:][hits]
        result.append(np.max(np.where(delta == 0, np.maximum(start, end), start + fraction * (end - start))))
    return np.asarray(result)


def fit_errors(points, polynomial, fp, center):
    residual = polynomial.evaluate(points[:, 1], points[:, 2] - center) - (points[:, 0] - fp)
    largest = np.argmax(np.abs(residual))
    return dict(count=len(points), rmse_m=float(np.sqrt(np.mean(residual**2))),
                max_abs_error_m=float(abs(residual[largest])), worst_point_xyz_m=points[largest].tolist(),
                worst_error_m=float(residual[largest]))


def smooth_step(fraction):
    fraction = np.clip(fraction, 0., 1.)
    return fraction**2 * (3. - 2.*fraction)


@dataclass
class BulbPatch:
    polynomial: BulbPolynomial
    fp: float
    center: float
    heights: np.ndarray
    widths: np.ndarray
    cut: float
    training: dict
    validation: dict

    def width_limit(self, height):
        return np.interp(height, self.heights, self.widths)

    def blend(self, width, height):
        lower, inner_lower = self.heights[:2]
        inner_upper, upper = self.heights[-2:]
        return (smooth_step((height - lower) / (inner_lower - lower)) *
                smooth_step((upper - height) / (upper - inner_upper)) *
                smooth_step((1. - np.abs(width) / self.width_limit(height)) / .25))

    def apply(self, points, mapped, join_x, source, target):
        station, width, height = points.T
        length = target['lbp_m'] / self.fp
        beam = target['beam_m'] / source['beam_m']
        draft = target['design_draft_m'] / source['design_draft_m']
        depth = target['depth_m'] / source['depth_m']
        height_limit = self.heights[-1]
        draft_zone = np.minimum(height, height_limit * np.clip(
            (source['depth_m'] - height) / (source['depth_m'] - height_limit), 0., 1.))
        fore_weight = smooth_step((station - join_x) / (self.fp - join_x))
        mapped[:, 2] += fore_weight * (draft - depth) * draft_zone
        weight = self.blend(width, height) * (station >= self.fp)
        patch = weight > 0.
        new_bulb = self.polynomial.scaled(length, beam, draft)
        prediction = target['lbp_m'] + new_bulb.evaluate(mapped[patch, 1], mapped[patch, 2] - draft * self.center)
        mapped[patch, 0] += weight[patch] * (prediction - mapped[patch, 0])
        return int(np.count_nonzero(np.isclose(weight, 1., rtol=0., atol=1e-12)))

    def report(self, source, target):
        length = target['lbp_m'] / self.fp
        beam = target['beam_m'] / source['beam_m']
        draft = target['design_draft_m'] / source['design_draft_m']

        def geometry(model, fp, center, heights, widths):
            return dict(fp_m=fp, center_height_m=center, **model.coefficients(),
                        height_limits_m=heights.tolist(), half_width_limits_m=widths.tolist(),
                        core_height_range_m=[float(heights[1]), float(heights[-2])],
                        core_half_width_fraction=.75)

        return dict(model='single_product_degree_5', axes=dict(x='signed half breadth from CL',
                    y='height above bulb centre', z='longitudinal offset forward of FP', units='m'),
                    coefficient_order='ascending', scale=dict(length=length, beam=beam, draft=draft),
                    mother=geometry(self.polynomial, self.fp, self.center, self.heights, self.widths),
                    target=geometry(self.polynomial.scaled(length, beam, draft), target['lbp_m'],
                                    self.center*draft, self.heights*draft, self.widths*beam),
                    sampling=dict(cut_station_m=self.cut, waterlines_m=self.heights.tolist(),
                                  forward_branch='maximum X at fixed Y and Z'),
                    training=self.training, validation=self.validation)


def fit_from_guides(guides, dimensions):
    stem, waterlines, raw_waterlines = guides
    fp = dimensions['lbp_m']
    draft = dimensions['design_draft_m']
    knots = stem.x[stem.x < draft]
    peak = np.argmax(stem(knots))
    center = float(knots[peak])
    prominence = float(stem(center) - fp)
    if prominence <= 0 or stem(draft) - fp >= .55 * prominence:
        raise ValueError('母型中纵剖轮廓未识别出设计水线下方的球鼻艏回凹。')

    heights, widths, training, validation = [], [], [], []
    # 同一横剖面截取球鼻艏最前四分之一，剔除回凹处和艏柱上部。
    cut = fp + .75 * prominence
    fractions = np.linspace(0., 1., 21)
    midpoints = (fractions[:-1] + fractions[1:]) / 2
    for (height, stations, half_widths), (_, raw_stations, raw_widths) in zip(waterlines, raw_waterlines):
        if not 0 < height < draft or stations[-1] <= cut:
            continue
        limit = np.interp(cut, stations, half_widths)
        if limit <= 0:
            continue
        heights.append(height)
        widths.append(limit)
        for ratios, sample in ((fractions, training), (midpoints, validation)):
            width = ratios * limit
            station = forward_stations(width, raw_stations, raw_widths)
            sample.append(np.column_stack((station, width, np.full(len(width), height))))
    if len(heights) < 6:
        raise ValueError('球鼻艏前表面至少需要六条有效母型水线。')
    training, validation = np.vstack(training), np.vstack(validation)
    centerline_h = stem.x[(stem.x >= heights[0]) & (stem.x <= heights[-1]) & (stem(stem.x) >= cut)]
    centerline = np.column_stack((stem(centerline_h), np.zeros_like(centerline_h), centerline_h))
    waterline_count = len(training)
    training = np.vstack((training, centerline))
    polynomial = fit_product(training[:, 1], training[:, 2] - center, training[:, 0] - fp)
    training_errors = dict(fit_errors(training, polynomial, fp, center),
                           waterline_points=waterline_count, centerline_points=len(centerline))
    validation_errors = fit_errors(validation, polynomial, fp, center)
    width = np.interp(validation[:, 2], heights, widths)
    core = ((validation[:, 2] >= heights[1]) & (validation[:, 2] <= heights[-2]) &
            (validation[:, 1] <= .75 * width))
    validation_errors['core'] = fit_errors(validation[core], polynomial, fp, center)
    return BulbPatch(polynomial, fp, center, np.asarray(heights), np.asarray(widths), cut,
                     training_errors, validation_errors)
