"""Holtrop–Mennen (1982) calm-water resistance with mesh-derived wetted area."""
import math

from bonjean_calculation import submerged_properties


GRAVITY = 9.81
KNOT_TO_MS = 1852/3600


def hull_inputs(ctx, draft, trim, settings):
    hydro = ctx.hydro().evaluate(draft, trim)
    dimensions = ctx.data[3]['dimensions']
    lbp, beam = dimensions['lbp_m'], dimensions['beam_m']
    aft, fore = hydro['waterline_aft_m'], hydro['waterline_forward_m']
    lwl = fore-aft
    tf, ta = hydro['draft_FP_m'], hydro['draft_AP_m']
    mid = submerged_properties(ctx.slicer().section(lbp/2), draft)
    bulb = submerged_properties(ctx.slicer().section(lbp), tf)
    transom_x = float(ctx.geometry()['outer_vertices'][:, 0].min())+.001
    transom = submerged_properties(ctx.slicer().section(transom_x), ta+trim*transom_x/lbp)
    volume = hydro['VOLM']
    return dict(draft_m=draft, trim_m=trim, forward_draft_m=tf, aft_draft_m=ta,
                waterline_aft_m=aft, waterline_fore_m=fore, waterline_length_m=lwl,
                lbp_m=lbp, beam_m=beam, volume_m3=volume, wetted_area_m2=hydro['WSA'],
                cb=volume/(lwl*beam*draft), cp=volume/(lwl*mid['area_m2']),
                cm=mid['area_m2']/(beam*draft), cwp=hydro['WLA']/(lwl*beam),
                lcb_percent=100*(hydro['LCB']-(aft+fore)/2)/lwl,
                bulb_area_m2=bulb['area_m2'], bulb_center_z_m=bulb['centroid_z_m'] or 0.,
                transom_area_m2=transom['area_m2'], transom_station_m=transom_x,
                density_kg_m3=1000*ctx.config['environment']['water_density_t_m3'],
                viscosity_m2_s=settings['viscosity_m2_s'], stern_coefficient=settings['stern_coefficient'],
                appendage_equivalent_area_m2=sum(a['area_m2']*a['factor'] for a in settings['appendages']))


class HoltropResistance:
    """Prepare the speed-independent coefficients once per hull condition."""
    def __init__(self, hull):
        self.hull = hull
        length, beam, draft = (hull[k] for k in ('waterline_length_m', 'beam_m', 'draft_m'))
        volume, cp, cb, cm, cwp = (hull[k] for k in ('volume_m3', 'cp', 'cb', 'cm', 'cwp'))
        lcb = hull['lcb_percent']
        if not .25 < cp < .95 or not 0 < cwp <= 1 or not 0 < cm <= 1:
            raise ValueError('船型系数超出 Holtrop 计算范围')
        form_term, entrance_term = 1-cp+.0225*lcb, 1-cp-.0225*lcb
        if min(form_term, entrance_term) <= 0:
            raise ValueError('浮心和棱形系数使 Holtrop 形状参数失效')
        self.run_length_m = length*(1-cp+.06*cp*lcb/(4*cp-1))
        if self.run_length_m <= 0:
            raise ValueError('Holtrop 去流段长度须为正')
        relative_draft = draft/length
        if relative_draft > .05:
            c12 = relative_draft**.2228446
        elif relative_draft > .02:
            c12 = 48.2*(relative_draft-.02)**2.078+.479948
        else:
            c12 = .479948
        c13 = 1+.003*hull['stern_coefficient']
        self.form_factor = c13*(.93+c12*(beam/self.run_length_m)**.92497
                                *(.95-cp)**(-.521448)*form_term**.6906)
        self.entrance_angle_deg = 1+89*math.exp(
            -(length/beam)**.80856*(1-cwp)**.30484*entrance_term**.6367
            *(self.run_length_m/beam)**.34574*(100*volume/length**3)**.16302)
        bulb, center, tf = (hull[k] for k in ('bulb_area_m2', 'bulb_center_z_m', 'forward_draft_m'))
        c3 = .56*bulb**1.5/(beam*draft*(.31*math.sqrt(bulb)+tf-center)) if bulb else 0.
        self.c2 = math.exp(-1.89*math.sqrt(c3))
        at = hull['transom_area_m2']
        self.c5 = 1-.8*at/(beam*draft*cm)
        if self.c5 <= 0:
            raise ValueError('浸没艉板面积超出 Holtrop 计算范围')
        bl = beam/length
        c7 = .229577*bl**(1/3) if bl < .11 else bl if bl <= .25 else .5-.0625/bl
        self.c1 = 2223105*c7**3.78613*(draft/beam)**1.07961*(90-self.entrance_angle_deg)**(-1.37565)
        c16 = 8.07981*cp-13.8673*cp**2+6.984388*cp**3 if cp < .80 else 1.73014-.7067*cp
        self.m1 = .0140407*length/draft-1.75254*volume**(1/3)/length-4.79323*bl-c16
        slenderness = length/volume**(1/3)
        self.c15 = min(0., -1.69385+max(0.,slenderness-8)/2.36) if length**3/volume < 1726.91 else 0.
        self.wave_length_factor = 1.446*cp-min(.03*length/beam,.36)
        self.correlation_coefficient = (.006*(length+100)**(-.16)-.00205
                                        +.003*math.sqrt(length/7.5)*cb**4*self.c2*(.04-min(tf/length,.04)))

    def at_speed(self, speed_kn):
        h = self.hull
        length, beam, volume, rho = (h[k] for k in ('waterline_length_m', 'beam_m', 'volume_m3', 'density_kg_m3'))
        speed = speed_kn*KNOT_TO_MS
        fn = speed/math.sqrt(GRAVITY*length)
        if not 0 < fn < .4:
            raise ValueError('本模块按低速范围计算，要求 0 < Fn < 0.4')
        reynolds = speed*length/h['viscosity_m2_s']
        cf = .075/(math.log10(reynolds)-2)**2
        dynamic_pressure = .5*rho*speed**2
        friction = dynamic_pressure*cf*h['wetted_area_m2']
        appendages = dynamic_pressure*cf*h['appendage_equivalent_area_m2']
        m2 = self.c15*h['cp']**2*math.exp(-.1/fn**2)
        wave = (rho*GRAVITY*volume*self.c1*self.c2*self.c5
                *math.exp(self.m1*fn**(-.9)+m2*math.cos(self.wave_length_factor/fn**2)))
        bulb, center, tf = (h[k] for k in ('bulb_area_m2', 'bulb_center_z_m', 'forward_draft_m'))
        fni_denominator = GRAVITY*(tf-center-.25*math.sqrt(bulb))+.15*speed**2
        bulb_resistance = 0.
        if bulb and fni_denominator > 0:
            fni = speed/math.sqrt(fni_denominator)
            pb_inverse = (tf-1.5*center)/(.56*math.sqrt(bulb))
            bulb_resistance = .11*math.exp(-3*pb_inverse**2)*fni**3*bulb**1.5*rho*GRAVITY/(1+fni**2)
        at = h['transom_area_m2']
        fnt = speed/math.sqrt(2*GRAVITY*at/(beam*(1+h['cwp']))) if at else 5.
        transom = dynamic_pressure*at*.2*max(0.,1-.2*fnt)
        correlation = dynamic_pressure*h['wetted_area_m2']*self.correlation_coefficient
        total = (friction*self.form_factor+appendages+wave+bulb_resistance+transom+correlation)/1000
        return dict(speed_kn=speed_kn, speed_m_s=speed, froude_number=fn, reynolds=reynolds,
                    friction_coefficient=cf, form_factor=self.form_factor,
                    skin_friction_kN=friction/1000, viscous_kN=friction*self.form_factor/1000,
                    appendage_kN=appendages/1000, wave_kN=wave/1000, bulb_kN=bulb_resistance/1000,
                    transom_kN=transom/1000, correlation_kN=correlation/1000,
                    total_resistance_kN=total, effective_power_kW=total*speed,
                    bulb_pressure_formula_applicable=not bulb or fni_denominator > 0)
