"""Fixed-pitch open-water matching, engine layout and preliminary cavitation checks."""
import math

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq
from holtrop_resistance import GRAVITY


class Propeller:
    def __init__(self, name, data, shaft):
        self.name = name
        self.data = {k: v for k, v in data.items() if k != 'coefficients'}
        self.diameter = self.data['diameter_m']
        self.pitch = self.data['pitch_ratio']
        self.area_ratio = self.data['blade_area_ratio']
        self.shaft = shaft
        j, kt, kq = np.asarray(data['coefficients'], float).T
        if np.any(np.diff(j) <= 0) or np.any(j <= 0) or np.any(kt <= 0) or np.any(kq <= 0):
            raise ValueError(f'{name} 的敞水曲线需要递增 J 和正 K_T、K_Q')
        self.j_min, self.j_max = float(j[0]), float(j[-1])
        self.kt = PchipInterpolator(j, kt, extrapolate=False)
        self.kq = PchipInterpolator(j, kq, extrapolate=False)

    def match(self, resistance, hull):
        shaft = self.shaft
        rho, diameter = hull['density_kg_m3'], self.diameter
        wake, deduction = shaft['wake_fraction'], shaft['thrust_deduction']
        advance = (1-wake)*resistance['speed_m_s']
        thrust = 1000*resistance['total_resistance_kN']/(1-deduction)
        # T = ρ n² D⁴ K_T 和 J = V_A/(nD)，在桨谱给出的 J 范围内求解。
        demand = thrust/(rho*advance**2*diameter**2)

        def residual(j):
            return float(self.kt(j))/j**2-demand

        if residual(self.j_min)*residual(self.j_max) > 0:
            return None
        j = brentq(residual, self.j_min, self.j_max)
        kt, kq = float(self.kt(j)), float(self.kq(j))
        n = advance/(j*diameter)
        eta_open = j*kt/(2*math.pi*kq)
        eta_hull = (1-deduction)/(1-wake)
        open_torque = rho*n**2*diameter**5*kq
        torque = open_torque/shaft['relative_rotative_efficiency']
        delivered = 2*math.pi*n*torque/1000
        brake = delivered/shaft['shaft_efficiency']
        immersion = (hull['aft_draft_m']+hull['trim_m']*shaft['x_m']/hull['lbp_m']-shaft['center_z_m'])
        # Keller 对单桨商船取 K=0.2，压力在轴线处求取。
        pressure = shaft['atmospheric_pressure_pa']+rho*GRAVITY*immersion-shaft['vapor_pressure_pa']
        required_area = (1.3+.3*self.data['blades'])*thrust/(pressure*diameter**2)+.2
        return dict(j=j, kt=kt, kq=kq, propeller_rpm=60*n, shaft_torque_kN_m=torque/1000,
                    thrust_kN=thrust/1000, thrust_residual_N=rho*n**2*diameter**4*kt-thrust,
                    advance_speed_m_s=advance, open_water_efficiency=eta_open,
                    hull_efficiency=eta_hull, overall_efficiency=resistance['effective_power_kW']/brake,
                    delivered_power_kW=delivered, brake_power_kW=brake,
                    shaft_axis_immersion_m=immersion, tip_immersion_m=immersion-diameter/2,
                    minimum_blade_area_ratio=required_area,
                    blade_area_margin=self.area_ratio-required_area)


def at_brake_power(match_at_speed, speeds_kn, power_kW):
    """Interpolate only within a pair of valid operating points on the same propeller curve."""
    preceding = None
    for speed in speeds_kn:
        point = match_at_speed(speed)
        if point is None:
            preceding = None
            continue
        error = point['brake_power_kW']-power_kW
        if abs(error) < 1e-7:
            return point
        if preceding and preceding[1] < 0 < error:
            speed = brentq(lambda v:match_at_speed(v)['brake_power_kW']-power_kW, preceding[0], speed)
            return match_at_speed(speed)
        preceding = speed, error
    return None


def layout_candidates(settings, rpm, smcr_kW):
    """Check engine selection against the bounds of the maker's layout chart."""
    rpm_min, rpm_max = settings['layout_rpm']
    low = float(np.interp(rpm, settings['layout_rpm'], settings['min_kW_per_cylinder']))
    high = float(np.interp(rpm, settings['layout_rpm'], settings['max_kW_per_cylinder']))
    return [dict(model=f'{count}{settings["series"]}', cylinders=count, smcr_kW=smcr_kW,
                 smcr_rpm=rpm, min_layout_kW=count*low, max_layout_kW=count*high,
                 layout_met=rpm_min <= rpm <= rpm_max and count*low <= smcr_kW <= count*high)
            for count in sorted(settings['cylinder_counts'])]
