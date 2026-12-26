"""13.1: 型线三视图、型值表和横剖截线数据。"""
import numpy as np
from shapely.geometry import LineString, box
from fsgy_surf.io.files import write_csv
from fsgy_surf.config.design import longitudinal_x, shape_source
from drawing_common import (Sheet, draw_upperwork_sections, draw_upperwork_views, heading,
                            hull_deck, line_parts, upperwork_parts)
from template_common import points_of, style_sheet, drawing_title, leader


def half_width(section, z):
    ymin, _, ymax, _ = section.bounds
    points = points_of(section.intersection(LineString([(ymin-1, z), (ymax+1, z)])))
    return max(p[0] for p in points) if points else None


def station_names(ctx, stations):
    source = ctx.data[1]['hull_offsets']['stations']
    mapping = shape_source(ctx.data[1]['dimensions'], ctx.data[3]['longitudinal_mapping'].get('shape', {}))
    known = {round(float(longitudinal_x(s['x_m'],mapping,ctx.data[3]['dimensions'])),7):s['station']
             for s in source}
    lbp = ctx.data[3]['dimensions']['lbp_m']
    return [known.get(round(float(x), 7), f'{20*x/lbp:g}') for x in stations]


def raised_edges(ctx, built=()):
    """型值表中已给出的艏艉楼和舷墙边线，仅作母型缩放参考。"""
    scale=np.asarray(ctx.data[3]['scale_xyz'])
    mapping = shape_source(ctx.data[1]['dimensions'], ctx.data[3]['longitudinal_mapping'].get('shape', {}))
    result=[]
    for key,ident,label,layer in [('poop','POOP_DECK','艉楼甲板边线','REF_3'),
                                   ('forecastle','FORECASTLE','艏楼甲板边线','REF_3'),
                                   ('bulwark','BOW_BULWARK','舷墙顶边线','REF_6')]:
        if ident in built:
            continue
        points=[]
        for row in ctx.data[1]['hull_offsets']['stations']:
            y=row['cells'][key+'_half_breadth']['values_m']
            z=row['cells'][key+'_height']['values_m']
            if y and z:
                point=np.array([row['x_m'],y[0],z[0]])*scale
                point[0]=longitudinal_x(row['x_m'],mapping,ctx.data[3]['dimensions'])
                points.append(point)
            elif points:
                if len(points)>1:result.append((label,np.array(points),layer))
                points=[]
        if len(points)>1:result.append((label,np.array(points),layer))
    return result


def offsets_table(sheet, ctx, template, body, stations, names, scale):
    settings = template['lines']
    x0, top = np.array(settings['table_origin'])*scale
    width, height = settings['table_width']*scale, settings['table_height']*scale
    dimensions = ctx.data[3]['dimensions']
    levels = np.r_[np.arange(1,10)*dimensions['depth_m']/14.6,
                   dimensions['design_draft_m'], np.arange(11,15)*dimensions['depth_m']/14.6]
    headers = ['ST.NO.', 'X', 'F.O.B.']+[f'{z*1000:.0f}' for z in levels]+['DECK Y', 'CL Z', 'DECK Z']
    col_width, row_height = width/len(headers), height/(len(stations)+1)
    bottom = top-height
    for i in range(len(headers)+1):
        sheet.polyline([(x0+i*col_width,bottom), (x0+i*col_width,top)], 'GRID')
    for i in range(len(stations)+2):
        y = top-i*row_height
        sheet.polyline([(x0,y), (x0+width,y)], 'GRID')
    sheet.text('型值表 / mm', (x0,top+1.4*scale), .72*scale)
    sheet.text('水线列为半宽，CL Z 和 DECK Z 为基线以上高度。',
               (x0, bottom-scale), .41*scale)
    all_rows = [headers]
    output = []
    for name, x in zip(names, stations):
        section = body.section(x)
        deck_z = section.bounds[3]
        deck_y = half_width(section, deck_z)
        center = points_of(section.intersection(LineString([(0,-1), (0,deck_z+1)])))
        center_z = min(p[1] for p in center)
        values = [x, half_width(section,0)] + [half_width(section,z) for z in levels]+[deck_y,center_z,deck_z]
        row = [name]+['-' if value is None else f'{value*1000:.0f}' for value in values]
        all_rows.append(row)
        output.append(dict(station=name, x_m=x, flat_of_bottom_m=values[1],
            **{f'half_breadth_at_z_{z:.6f}_m':value for z,value in zip(levels,values[2:-3])},
            deck_half_breadth_m=deck_y, centerline_height_m=center_z, deck_height_m=deck_z))
    for i, row in enumerate(all_rows):
        for j, value in enumerate(row):
            size = min(row_height*.62, col_width/(max(len(value),1)*.72))
            sheet.text(value, (x0+(j+.5)*col_width,top-(i+.82)*row_height), size, centered=True)
    write_csv(ctx.output(13)/'offsets.csv', output)


def draw_lines(sheet_class, ctx, template, slicers, stations, waterlines, buttocks, deck=None):
    dimensions = ctx.data[3]['dimensions']
    lbp, beam, depth = (dimensions[k] for k in ('lbp_m','beam_m','depth_m'))
    source = template['source_dimensions']
    scale = max(lbp/source['lbp_m'],beam/source['beam_m'],depth/source['depth_m'],
                dimensions['loa_m']/ctx.data[1]['dimensions']['loa_m'])
    settings = template['lines']
    h = settings['view_text_height']*scale
    small = settings['grid_text_height']*scale
    sheet = sheet_class(h*.65)
    style_sheet(sheet, template)
    body, water, buttock = slicers
    vertices = body.vertices
    xmin, xmax = vertices[:,0].min(), vertices[:,0].max()
    parts = upperwork_parts(ctx)
    edges=raised_edges(ctx, {part['id'] for part in parts})
    if parts:
        xmax = max(xmax, max(part['vertices'][:, 0].max() for part in parts))
    zmax = max([vertices[:,2].max()]+[p[:,2].max() for _,p,_ in edges])
    if parts:
        zmax = max(zmax, max(part['vertices'][:, 2].max() for part in parts))
    zmax = np.ceil(zmax)
    profile = np.array(settings['profile_origin'])*scale
    plan = np.array(settings['plan_origin'])*scale
    body_at = np.array(settings['body_origin'])*scale
    frame = np.array(settings['frame'])*scale
    drawing_title(sheet, frame, ctx.config.get('name', ctx.case_dir.name), '型线图', h)
    names = station_names(ctx, stations)
    body_labels = []
    for index, (x, name) in enumerate(zip(stations, names)):
        for offset, height in ((profile,zmax), (plan,beam/2)):
            sheet.polyline(np.array([(x,0),(x,height)])+offset, 'GRID')
            sheet.text(name, (x+offset[0],offset[1]-small*2), small, centered=True)
        half = body.section(x).boundary.intersection(box(0,-1,beam,zmax+1))
        layer = sheet.curve_layer(f'ST_{index:02d}_X_{x:.3f}_m', 'STATIONS')
        sheet.curves(half, body_at, layer, mirror=x<lbp/2)
        group = next((g for g in body_labels if g[1] == (x<lbp/2) and g[0].equals(half)),None)
        if group is None:
            body_labels.append((half,x<lbp/2,[name]))
        else:
            group[2].append(name)
    for index,(half,mirror,labels) in enumerate(body_labels):
        point = np.array(half.interpolate(.35+.09*(index%6), normalized=True).coords[0])
        point[0] *= -1 if mirror else 1
        label = labels[0] if len(labels)==1 else f'{labels[0]}-{labels[-1]}'
        sheet.text(label, point+body_at+[0,small*.4], small*.85, centered=True)
    grid_z = np.unique(np.r_[np.arange(0,zmax,depth/14.6), depth,
                             dimensions['design_draft_m'], dimensions['scantling_draft_m']])
    for z in grid_z[grid_z<=zmax]:
        special = np.isclose(z, dimensions['design_draft_m']) or np.isclose(z, dimensions['scantling_draft_m'])
        layer = 'REF_1' if special else 'GRID'
        sheet.polyline(np.array([(xmin,z),(xmax,z)])+profile,layer)
        sheet.polyline(np.array([(-beam/2-1,z),(beam/2+1,z)])+body_at,layer)
        level = z/(depth/14.6)
        if np.isclose(level, round(level)) and round(level)%2 == 0:
            label = 'BL' if z == 0 else f'{z*1000:.0f}'
            sheet.text(label, profile+[xmin-1.7*scale,z], small, centered=True)
            sheet.text(label, body_at+[beam/2+1.5*scale,z], small)
    for key, label, shift in [('design_draft_m', 'T', -.65), ('scantling_draft_m', 'Ts', .45)]:
        z = dimensions[key]
        leader(sheet, profile+[xmin+2*scale,z], profile+[xmin+6*scale,z+shift*scale],
               f'{label} {z*1000:.0f}', small)
    for i, y in enumerate(buttocks):
        layer = sheet.curve_layer(f'BT_{i:02d}_Y_{y:.3f}_m','BUTTOCKS')
        sheet.curves(buttock.section(y).boundary,profile,layer)
        sheet.polyline(np.array([(xmin,y),(xmax,y)])+plan,'GRID')
        for sign in (-1,1):
            sheet.polyline(np.array([(sign*y,0),(sign*y,zmax)])+body_at,'GRID')
        sheet.text(f'{y*1000:.0f}', body_at+[y,zmax+.42*scale], small, centered=True)
    for i,z in enumerate(waterlines):
        layer = sheet.curve_layer(f'WL_{i:02d}_Z_{z:.3f}_m','WATERLINES')
        curve = water.section(z).boundary.intersection(box(xmin-1,0,xmax+1,beam))
        sheet.curves(curve,plan,layer)
        label_x=xmin+(i+1)*(xmax-xmin)/(len(waterlines)+1)
        hits=points_of(water.section(z).intersection(LineString([(label_x,-beam),(label_x,beam)])))
        if hits:
            label_y=max(p[1] for p in hits)
            leader(sheet,plan+[label_x,label_y],plan+[label_x,beam/2+.65*scale],
                   f'{z*1000:.0f}',small)
    sheet.curves(buttock.section(0).boundary,profile,'HULL')
    if deck is None:
        deck = hull_deck(ctx)
    sheet.polyline(deck[:,[0,2]]+profile,'REF_3')
    sheet.polyline(deck[:,:2]+plan,'REF_3')
    draw_upperwork_views(sheet, parts, profile, plan, half=True)
    draw_upperwork_sections(sheet, parts, stations, body_at, lbp, beam, zmax)
    for part in parts:
        p = part['top_edge']
        anchor = p[len(p)//2, [0, 2]]+profile
        shift = {'POOP_DECK': [4, 1.4], 'FORECASTLE': [-12, 2], 'BOW_BULWARK': [3, 3.3]}[part['id']]
        leader(sheet, anchor, anchor+np.asarray(shift)*scale, part['name'], h*.8, part['id'])
    for label,p,layer in edges:
        sheet.polyline(p[:,[0,2]]+profile,layer)
        sheet.polyline(p[:,:2]+plan,layer)
        for x,y,z in p:
            section=body.section(x)
            yz=[half_width(section,section.bounds[3]),section.bounds[3]]
            sign=-1 if x<lbp/2 else 1
            sheet.polyline(np.array([[sign*yz[0],yz[1]],[sign*y,z]])+body_at,layer)
        anchor=p[len(p)//2,[0,2]]+profile
        elbow=anchor+[2*scale,1.5*scale]
        leader(sheet,anchor,elbow,label,h*.8)
    anchor=deck[len(deck)//2,[0,2]]+profile
    leader(sheet,anchor,anchor+[9*scale,1.1*scale],'上甲板边线',h*.9)
    for offset in (profile,plan):
        sheet.polyline(np.array([(xmin,0),(xmax,0)])+offset,'CENTER')
    sheet.polyline(np.array([(0,-1),(0,zmax+1)])+body_at,'CENTER')
    sheet.text('横剖线图', (body_at[0]-beam/2, (settings['table_origin'][1]+1.4)*scale), h)
    sheet.text('艉站', body_at+[-beam/4,-1.5*scale], small*1.4, centered=True)
    sheet.text('艏站', body_at+[beam/4,-1.5*scale], small*1.4, centered=True)
    sheet.text('纵剖线图', profile+[xmin,zmax+1.5*scale], h)
    sheet.text('半宽水线图 / 标注为水线高度 mm', plan+[xmin,beam/2+3.2*scale], h)
    sheet.dimension(profile+[0,0],profile+[lbp,0],profile[1]-2.6*scale,'LBP = <>',unit='mm')
    offsets_table(sheet,ctx,template,body,stations,names,scale)
    x,y = np.array(settings['particulars_origin'])*scale
    sheet.text('主要尺度 / mm',(x,y),h)
    for i,(key,label) in enumerate([('loa_m','总长 LOA'),('lbp_m','垂线间长 LBP'),('beam_m','型宽 B'),
                                  ('depth_m','型深 D'),('design_draft_m','设计吃水 T'),('scantling_draft_m','结构吃水 Ts')]):
        row_y = y-(i+1)*2.4*scale
        sheet.text(label,(x,row_y),h*.9)
        sheet.text(f'{dimensions[key]*1000:.0f}',(x+17*scale,row_y),h*.9)
    summer = ctx.principal_particulars.get('deadweight_balance', {}).get('summer_draft_m')
    if summer is not None:
        sheet.text('拟定夏季吃水',(x,row_y-2.4*scale),h*.9)
        sheet.text(f'{summer*1000:.0f}',(x+17*scale,row_y-2.4*scale),h*.9)
    note = '艏艉楼及舷墙按母型结构投影。' if parts else '艏艉楼及舷墙边线参考母型型值表。'
    sheet.text(note,(-7*scale,-29*scale),h*.72)
    sheet.save(ctx.output(13)/'lines_plan')


def lines_plan(out, name, dimensions, slicers, stations, waterlines, buttocks, bounds, h, parts=()):
    body, water, buttock = slicers
    xmin, xmax, zmax = bounds
    if parts:
        xmax = max(xmax, max(part['vertices'][:, 0].max() for part in parts))
        zmax = max(zmax, max(part['vertices'][:, 2].max() for part in parts))
    lbp, beam = dimensions['lbp_m'], dimensions['beam_m']
    half_beam = beam/2
    sheet = Sheet(h)
    plan_y = -half_beam-14*h
    body_x = xmax+half_beam+15*h
    heading(sheet, '型线图 / LINES PLAN', name, dimensions, (xmin, zmax+15*h))
    sheet.text('纵剖线图 / X-Z', (xmin, zmax+3*h))
    sheet.text('半宽水线图 / X-Y', (xmin, plan_y+half_beam+3*h))
    sheet.text('横剖线图 / Y-Z', (body_x-half_beam, zmax+3*h))
    sheet.text('艉部在左；艏部在右', (body_x-half_beam, -4*h))
    body_labels = []
    for i, x in enumerate(stations):
        sheet.polyline([(x, 0), (x, zmax)], 'GRID')
        sheet.polyline([(x, plan_y), (x, plan_y+half_beam)], 'GRID')
        sheet.text(str(i), (x, -2*h), h*.65, centered=True)
        section = body.section(x)
        half = section.boundary.intersection(box(0, -1, beam, zmax+1))
        mirror = x < lbp/2
        layer = sheet.curve_layer(f'ST_{i:02d}_X_{x:.3f}_m', 'STATIONS')
        sheet.curves(half, (body_x, 0), layer, mirror=mirror)
        group = next((g for g in body_labels if g[1] == mirror and g[0].equals(half)), None)
        if group is None:
            body_labels.append((half, mirror, [i]))
        else:
            group[2].append(i)
    for j, (half, mirror, ids) in enumerate(body_labels):
        point = np.array(half.interpolate(.35+.09*(j % 6), normalized=True).coords[0])
        point[0] *= -1 if mirror else 1
        label = str(ids[0]) if len(ids) == 1 else f'{ids[0]}-{ids[-1]}'
        sheet.text(label, point+[body_x, h*.25], h*.55, centered=True)
    for i, z in enumerate(waterlines):
        sheet.polyline([(xmin, z), (xmax, z)], 'GRID')
        sheet.polyline([(body_x-half_beam, z), (body_x+half_beam, z)], 'GRID')
        layer = sheet.curve_layer(f'WL_{i:02d}_Z_{z:.3f}_m', 'WATERLINES')
        sheet.curves(water.section(z).boundary.intersection(box(xmin-1, 0, xmax+1, beam)),
                     (0, plan_y), layer)
        sheet.text(f'{z:.2f}', (xmin-5*h, z), h*.7)
    for i, y in enumerate(buttocks):
        layer = sheet.curve_layer(f'BT_{i:02d}_Y_{y:.3f}_m', 'BUTTOCKS')
        sheet.curves(buttock.section(y).boundary, layer=layer)
        sheet.polyline([(xmin, plan_y+y), (xmax, plan_y+y)], 'GRID')
    sheet.curves(buttock.section(0).boundary)
    draw_upperwork_views(sheet, parts, np.zeros(2), np.array([0, plan_y]), half=True)
    draw_upperwork_sections(sheet, parts, stations, np.array([body_x, 0]), lbp, beam, zmax)
    sheet.polyline([(xmin, 0), (xmax, 0)], 'CENTER')
    sheet.polyline([(xmin, plan_y), (xmax, plan_y)], 'CENTER')
    sheet.polyline([(body_x, 0), (body_x, zmax)], 'CENTER')
    sheet.dimension((0, 0), (lbp, 0), -6*h, 'LBP = <> m')
    note_y = plan_y-5*h
    sheet.text('站位编号与X坐标见 stations.csv；横剖线、水平水线和纵剖线均由目标船网格切取。', (xmin, note_y))
    sheet.text('纵剖线半宽 y / m：'+', '.join(f'{y:.3f}' for y in buttocks), (xmin, note_y-2.5*h))
    sheet.text('DXF模型空间1:1，单位mm；标注值单位m。艏端及上甲板封口沿用02模型的近似。', (xmin, note_y-5*h))
    sheet.save(out/'lines_plan')


def precision_slicers(ctx, tolerance):
    """按出图弦差重新离散同源曲面，保留计算网格和原始舱界。"""
    from types import SimpleNamespace
    from cad_reconstruction import prepare_hull, map_hull
    from drawing_common import slicing_axes
    from mesh_utils import validate
    from mesh_study import frozen_mesh
    options = frozen_mesh(ctx.config['mesh'], ctx.data[3]['longitudinal_mapping'].get('shape', {}))
    if options['loft_method'] == 'linear':
        raise ValueError('型线细化需使用保形插值或分片曲面，线性放样请将出图弦差设为 0。')
    if options['loft_method'] == 'surface':
        options['loft_method'] = 'adaptive'
    # 半站距与双倍横剖采样提供初始细化，曲面模式继续按弦差加密。
    options['samples'] = 2*options['samples']-1
    options['subdivisions'] *= 2
    options['chord_tolerance_mm'] = min(tolerance, options['chord_tolerance_mm'])
    dims = ctx.data[3]['dimensions']
    config = dict(ctx.config, mesh=options)
    base = prepare_hull(SimpleNamespace(config=config, data=ctx.data), dims)
    vertices, deck, _, _ = map_hull(base, dims)
    validate(vertices, base.hydro_faces)
    return slicing_axes(vertices, base.hydro_faces), deck


def intersection_checks(slicers, stations, waterlines, buttocks):
    """从一幅视图取交点，复核其在另一幅视图中至对应截线的距离。"""
    from shapely.geometry import Point
    body, water, buttock = slicers
    rows = []
    def compare(pair, source, target, line, xyz, project):
        for p in points_of(source.boundary.intersection(line)):
            x, y, z = xyz(*p)
            gap = Point(project(x, y, z)).distance(target.boundary)
            rows.append(dict(pair=pair, x_m=x, y_m=y, z_m=z, gap_mm=1000*gap))

    for x in stations:
        section = body.section(x)
        low, bottom, high, top = section.bounds
        for z in waterlines:
            compare('横剖与水线', section, water.section(z), LineString([(low-1,z),(high+1,z)]),
                    lambda y,h: (x,y,h), lambda x,y,z: (x,y))
        for y in buttocks:
            compare('横剖与纵剖', section, buttock.section(y), LineString([(y,bottom-1),(y,top+1)]),
                    lambda w,z: (x,w,z), lambda x,y,z: (x,z))
    for y in buttocks:
        section = buttock.section(y)
        low, _, high, _ = section.bounds
        for z in waterlines:
            compare('纵剖与水线', section, water.section(z), LineString([(low-1,z),(high+1,z)]),
                    lambda a,h: (a,y,h), lambda x,y,z: (x,y))
    return rows


def run(ctx, drawing):
    dimensions = ctx.data[3]['dimensions']
    stations, waterlines, buttocks = (drawing[key] for key in ('stations', 'waterlines', 'buttocks'))
    out = ctx.output(13)
    tolerance = ctx.config.get('drawings', {}).get('line_tolerance_mm', 0.)
    drawing = drawing.copy()
    deck = None
    if tolerance:
        drawing['slicers'], deck = precision_slicers(ctx, tolerance)
    checks = intersection_checks(drawing['slicers'], stations, waterlines, buttocks)
    if checks:
        write_csv(out/'line_intersections.csv', checks)
    if drawing['template']:
        draw_lines(Sheet, ctx, drawing['template'], drawing['slicers'], stations, waterlines, buttocks, deck)
    else:
        lines_plan(out, drawing['name'], dimensions, drawing['slicers'], stations, waterlines,
                   buttocks, drawing['bounds'], drawing['height'], upperwork_parts(ctx))
    write_csv(out/'stations.csv', [dict(station_id=i, x_m=x, side='aft' if x < dimensions['lbp_m']/2 else 'fore')
                                  for i, x in enumerate(stations)])
    rows = []
    for i, x in enumerate(stations):
        section = drawing['slicers'][0].section(x)
        for loop_id, points in enumerate(line_parts(section.boundary)):
            rows.extend(dict(station_id=i, x_m=x, loop_id=loop_id, point_id=j, y_m=y, z_m=z)
                        for j, (y, z) in enumerate(points))
    write_csv(out/'section_points.csv', rows)
    return dict(intersections_file=str(out/'line_intersections.csv') if checks else None,
                intersection_count=len(checks), max_gap_mm=max((row['gap_mm'] for row in checks), default=None),
                line_tolerance_mm=tolerance, line_faces=len(drawing['slicers'][0].faces),
                offsets_file=str(out/'offsets.csv') if drawing['template'] else None,
                stations_file=str(out/'stations.csv'), section_points_file=str(out/'section_points.csv'))
