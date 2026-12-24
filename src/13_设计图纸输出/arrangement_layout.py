"""Course-design hatches, crane coverage, accommodation and machinery reservations."""
from collections import Counter
from itertools import combinations
import numpy as np
from drawing_common import hull_deck


def arrangement_data(ctx, spec):
    blocks = ctx.data[3]['compartments']
    holds = sorted((b for b in blocks if b['category'] == 'cargo'), key=lambda b: b['start_m'])
    boundaries = ctx.data[3]['layout']['bulkhead_centers_x_m']
    deck = hull_deck(ctx)
    half_width = spec['hatch_width_m']/2
    hatches = []
    for hold in holds:
        aft, fore = hold['start_m'], hold['end_m']
        inset = (fore-aft)*(1-spec['hatch_length_fraction'])/2
        x = [aft+inset, fore-inset]
        stations = deck[(deck[:, 0] > x[0]) & (deck[:, 0] < x[1]), 0]
        if min(np.interp(np.r_[x, stations], deck[:, 0], deck[:, 1])) <= half_width:
            raise ValueError(f'{hold["id"]} 舱口宽度超出主甲板')
        hatches.append(dict(id=hold['id'], x_m=x, y_m=[-half_width, half_width],
                            coaming_m=spec['hatch_coaming_m'], cover='液压折叠式'))
    cranes = []
    for i, (aft, fore) in enumerate(zip(hatches, hatches[1:]), 1):
        x = boundaries[i+1]
        required = max(float(np.hypot(edge-x, half_width)) for hatch in (aft, fore) for edge in hatch['x_m'])
        cranes.append(dict(id=f'CRANE_{i}', x_m=x, y_m=0., swl_t=spec['crane_swl_t'],
                           outreach_m=spec['crane_outreach_m'], required_outreach_m=required,
                           service_holds=[aft['id'], fore['id']], covers_hatches=required <= spec['crane_outreach_m']))
    machinery = spec['machinery']
    room = next(b for b in blocks if b['id'] == 'ENGINE_ROOM')
    for item in machinery:
        if not room['start_m'] <= item['x_m'][0] < item['x_m'][1] <= room['end_m']:
            raise ValueError(f'{item["id"]} 的设备包络超出机舱纵向范围')
    # 预留平面只检查矩形占地，不含检修和拆装空间。
    gaps = []
    for a, b in combinations(machinery, 2):
        dx, dy = [max(a[k][0]-b[k][1], b[k][0]-a[k][1]) for k in ('x_m','y_m')]
        gaps.append(dict(first=a['id'], second=b['id'], overlap=dx < 0 and dy < 0,
                         distance_m=float(np.hypot(max(dx,0),max(dy,0)))))
    for crane, aft, fore in zip(cranes, hatches, hatches[1:]):
        crane['outreach_margin_m'] = crane['outreach_m']-crane['required_outreach_m']
        crane['axis_to_hatch_m'] = min(crane['x_m']-aft['x_m'][1],fore['x_m'][0]-crane['x_m'])
    roles = Counter()
    for row in spec['berth_decks']:
        roles[row['role']] += row['count']
    # 课程布置采用单人间，按甲板连续编号，跨职级不重复。
    rooms = []
    for row in spec['berth_decks']:
        deck = row['deck']
        start = sum(r['deck']==deck for r in rooms)+1
        rooms.extend(dict(id=f'{deck[0]}{i:02}', deck=deck, role=row['role'], count=1)
                     for i in range(start, start+row['count']))
    return dict(rooms=rooms, hatches=hatches, cranes=cranes, berth_decks=spec['berth_decks'],
                berths=sum(roles.values()), berths_by_role=dict(roles), machinery=machinery,
                machinery_gaps=gaps, crane_type=spec.get('crane_type'),
                hoist_speed_m_min=spec.get('hoist_speed_m_min'), hatch_lock=spec.get('hatch_lock'))


def rectangle(sheet, x, y, offset, layer):
    sheet.polyline(np.array([[x[0], y[0]], [x[1], y[0]], [x[1], y[1]], [x[0], y[1]]])+offset,
                   layer, closed=True)


def draw_upper_deck(sheet, data, deck_at, profile, deck_z, h):
    for hatch in data['hatches']:
        rectangle(sheet, hatch['x_m'], hatch['y_m'], deck_at, 'HATCH')
        rectangle(sheet, hatch['x_m'], [deck_z, deck_z+hatch['coaming_m']], profile, 'HATCH')
        sheet.text(hatch['id'], deck_at+[np.mean(hatch['x_m']), -1.1*h], h, centered=True, layer='HATCH')
    for crane in data['cranes']:
        x = crane['x_m']
        angles = np.linspace(0, 2*np.pi, 17)[:-1]
        circle = np.column_stack((np.cos(angles), np.sin(angles)))*1.1*h
        sheet.polyline(circle+deck_at+[x, 0], 'CRANE', closed=True)
        sheet.text(f'{crane["id"][-1]}号吊 {crane["swl_t"]:g} t', deck_at+[x, 2*h], .8*h,
                   centered=True, layer='CRANE')


def draw_machinery_schedule(sheet, data, at, h):
    # 局部平面按 1:1 表达设备面积与相对位置。
    for item in data['machinery']:
        rectangle(sheet, item['x_m'], item['y_m'], at, 'MACHINERY')
        sheet.text(item['id'], at+[np.mean(item['x_m']), np.mean(item['y_m'])-.35*h],
                   .7*h, centered=True, layer='MACHINERY')
    sheet.text('机舱设备预留平面', at+[8.5, 4.2*h], h)
    label = ' · '.join(f'{r["id"]} {r["name"]}' for r in data['machinery'])
    sheet.text(label, at+[29, 2*h], h*.82)
    decks = Counter()
    for row in data['berth_decks']:
        decks[row['deck']] += row['count']
    berths = ' · '.join(f'{deck} {count} 人' for deck, count in decks.items())
    sheet.text(f'铺位 {data["berths"]} 人  ·  {berths}', at+[29, -.6*h], h*.82)
    sheet.text('应急发电机预留于上层建筑独立处所。', at+[29, -3.2*h], h*.82)
    for i, deck in enumerate(decks):
        ids = [r['id'] for r in data['rooms'] if r['deck']==deck]
        if ids:
            sheet.text(f"{deck}  {ids[0]}–{ids[-1]}  每间 1 人", at+[143,(4-2.3*i)*h], h*.8)
    if data.get('hoist_speed_m_min'):
        low, high = data['hoist_speed_m_min']
        sheet.text('  '.join(f'{k} {v}' for k,v in data['berths_by_role'].items()), at+[85,2*h], h*.82)
        sheet.text(f"{data['crane_type']}，起升速度 {low}～{high} m/min", at+[85,-.6*h], h*.82)
        sheet.text(f"液压折叠式舱盖，配{data['hatch_lock']}。", at+[85,-3.2*h], h*.82)
