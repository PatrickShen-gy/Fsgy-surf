"""13.3: 总布置图及母型甲板室、设备参考布置。"""
import numpy as np
import ezdxf
from drawing_common import (Sheet, DrawingSlicer, block_layer, draw_upperwork_views, heading,
                            hull_deck, mesh_deck, model_cut, SCOPE, upperwork_parts)
from template_common import TEMPLATES, style_sheet, drawing_title
from arrangement_layout import arrangement_data, draw_upper_deck, draw_machinery_schedule
from fsgy_surf.io.files import save_json, write_csv


def reference_paths(ctx,template):
    settings=template['general_arrangement']
    doc=ezdxf.readfile(TEMPLATES/template['name']/settings['details_file'])
    paths={name:[] for name in settings['views']}
    for entity in doc.modelspace().query('LWPOLYLINE'):
        view,color=entity.dxf.layer.rsplit('_',1)
        points = np.array(entity.get_points('xy'))
        if view == 'accommodation':
            left, right = settings['accommodation_x_bounds']
            x = points[:,0]
            if x.max() < left or x.min() > right:
                continue
        paths[view].append((points,f'REF_{color}'))
    return paths


def map_x(ctx,x,template):
    mesh=ctx.geometry()
    original=np.r_[-3.2,0,template['general_arrangement']['source_boundaries_m'],
                   template['source_dimensions']['lbp_m'],176.68]
    dimensions=ctx.data[3]['dimensions']
    xmax=(mesh['ring_x'][0]+dimensions['loa_m']
          if ctx.data[3].get('reconstruction', {}).get('bow_source') == 'mother_dxf'
          else mesh['ring_x'][-1])
    target=np.r_[mesh['ring_x'][0],0,ctx.data[3]['layout']['bulkhead_centers_x_m'],dimensions['lbp_m'],xmax]
    result=np.interp(x,original,target)
    sx=ctx.data[3]['longitudinal_mapping']['overhang_scale']
    return np.where(x<original[0],target[0]+(x-original[0])*sx,
                    np.where(x>original[-1],target[-1]+(x-original[-1])*sx,result))


def draw_reference(sheet,ctx,template,paths,view,offset):
    sx,sy,sz=ctx.data[3]['scale_xyz']
    for points,layer in paths[view]:
        if view=='profile' and points[:,1].max()>template['general_arrangement']['views']['profile']['bounds'][3]:
            continue
        p=points.copy()
        p[:,0]=p[:,0]*sx if view=='accommodation' else map_x(ctx,p[:,0],template)
        p[:,1]*=sz if view=='profile' else sy
        sheet.polyline(p+offset,layer)


def draw_general_arrangement(sheet_class,slice_class,ctx,template,tank_z,arrangement=None):
    dims=ctx.data[3]['dimensions'];beam=dims['beam_m']
    settings=template['general_arrangement']
    scale=max(*ctx.data[3]['scale_xyz'],dims['loa_m']/ctx.data[1]['dimensions']['loa_m']);h=.91*scale
    sheet=sheet_class(h*.65);style_sheet(sheet,template)
    frame=np.array(settings['frame'])*scale
    if arrangement:
        frame[1] -= 17*scale
    drawing_title(sheet, frame, ctx.config.get('name', ctx.case_dir.name), '总布置图', h)
    left=frame[0]+4*h
    paths=reference_paths(ctx,template)
    profile=np.array(settings['profile_origin'])*scale
    accommodation=np.array(settings['accommodation_origin'])*scale
    deck_at=np.array(settings['deck_origin'])*scale
    tank_at=np.array(settings['tank_origin'])*scale
    for view,offset in [('profile',profile),('accommodation',accommodation),('deck',deck_at)]:
        draw_reference(sheet,ctx,template,paths,view,offset)
    sx,sy,_=ctx.data[3]['scale_xyz']
    for label,x in settings['accommodation_labels']:
        at=accommodation+[x*sx,-2.9*sy]
        sheet.text(label,at,h*.86,centered=True)
    model_cut(sheet,slice_class,ctx,1,0,profile,h)
    deck=hull_deck(ctx)
    outline=np.vstack([deck[:,:2],deck[::-1,:2]*[1,-1]])
    sheet.polyline(outline+deck_at,'HULL',closed=True)
    draw_upperwork_views(sheet, upperwork_parts(ctx), profile, deck_at)
    for x in ctx.data[3]['layout']['bulkhead_centers_x_m']:
        width=np.interp(x,deck[:,0],deck[:,1])
        sheet.polyline([(x,deck_at[1]-width),(x,deck_at[1]+width)],'BULKHEAD')
    if arrangement:
        draw_upper_deck(sheet, arrangement, deck_at, profile, dims['depth_m'], h)
        draw_machinery_schedule(sheet, arrangement, np.array([0,frame[1]+8*scale]), h)
    else:
        for block in ctx.data[3]['compartments']:
            if block['category']=='cargo':
                mid=(block['start_m']+block['end_m'])/2
                sheet.text(block['id'],(mid,deck_at[1]-beam/2-3.3*h),h*.82,centered=True,layer='CARGO')
    model_cut(sheet,slice_class,ctx,2,tank_z,tank_at,h)
    sheet.text('侧视及中纵剖面',(left,profile[1]+53*scale),h*1.1)
    summer = ctx.principal_particulars.get('deadweight_balance', {}).get('summer_draft_m')
    if summer is not None:
        sheet.text(f"设计吃水 {dims['design_draft_m']:.2f} m    拟定夏季吃水 {summer:.2f} m    结构吃水 {dims['scantling_draft_m']:.2f} m",
                   (left+32*scale,profile[1]+53*scale),h)
    sheet.text('居住甲板及机舱平台参考布置', (left,accommodation[1]+1.5*scale),h*1.1)
    sheet.text('上甲板布置',(left,deck_at[1]+beam/2+3*scale),h*1.1)
    tank_label = '内底以上水平剖面' if tank_z > ctx.data[3]['layout']['double_bottom_m'] else '水平剖面'
    sheet.text(f'{tank_label}  Z={tank_z*1000:.0f} mm',(left,tank_at[1]+beam/2+4.5*scale),h*1.1)
    sheet.dimension(profile,profile+[dims['lbp_m'],0],profile[1]-2.9*scale,'LBP = <>',unit='mm')
    note = ('甲板室与居住底图沿用母型，彩色舱口、吊机定位和设备预留为本船方案。' if arrangement
            else '甲板室、起货设备及居住布置参考母型。平面图上方为左舷。')
    sheet.text(note, (left,frame[1]+(16 if arrangement else 3)*scale),h*.83)
    sheet.save(ctx.output(13)/'general_arrangement')


def general_arrangement(out, name, dimensions, geometry, mesh, compartments, slicers, plan_z, h, parts=(), arrangement=None):
    sheet = Sheet(h)
    vertices = mesh['outer_vertices']
    xmin, xmax = vertices[:, 0].min(), vertices[:, 0].max()
    zmax = vertices[:, 2].max()
    beam = dimensions['beam_m']
    deck_y, plan_y = -beam/2-16*h, -beam*1.5-29*h
    heading(sheet, '总布置图（主分舱） / GENERAL ARRANGEMENT', name, dimensions, (xmin, zmax+15*h))
    sheet.text('中纵剖面 / Y = 0', (xmin, zmax+3*h))
    sheet.text('上甲板轮廓及主横舱壁投影', (xmin, deck_y+beam/2+3*h))
    sheet.text(f'水平剖面 / Z = {plan_z:.3f} m', (xmin, plan_y+beam/2+3*h))
    sheet.curves(slicers[2].section(0).boundary)
    sheet.curves(slicers[1].section(plan_z).boundary, (0, plan_y))
    deck = mesh_deck(mesh)[:, :2]
    deck_outline = np.vstack([deck, deck[::-1]*[1, -1]])
    sheet.polyline(deck_outline+[0, deck_y], closed=True)
    draw_upperwork_views(sheet, parts, np.zeros(2), np.array([0, deck_y]))
    for block in geometry['compartments']:
        ident = block['id']
        v, f = compartments[ident+'_vertices'], compartments[ident+'_faces']
        for axis, coordinate, offset in ((1, 0., (0, 0)), (2, plan_z, (0, plan_y))):
            if not v[:, axis].min() < coordinate < v[:, axis].max():
                continue
            axes = [1, 0, 2] if axis == 1 else [2, 0, 1]
            section = DrawingSlicer(v[:, axes], f).section(coordinate)
            sheet.curves(section.boundary, offset, block_layer(block))
            point = np.array(section.representative_point().coords[0])+offset
            if block['category'] == 'ballast':
                sign = 1 if point[1] > plan_y else -1
                anchor = np.array([(block['start_m']+block['end_m'])/2,
                                   plan_y+sign*(beam/2+2*h)])
                sheet.polyline([point, anchor], 'DIMENSIONS')
                sheet.text(ident, anchor, h*.65, centered=True)
            else:
                sheet.text(ident, point, h*.9, centered=True)
        if block['category'] in ('cargo', 'machinery', 'peak') and not (arrangement and block['category'] == 'cargo'):
            x = (block['start_m']+block['end_m'])/2
            sheet.text(ident, (x, deck_y+h), h*.9, centered=True)
    for x in geometry['layout']['bulkhead_centers_x_m']:
        width = np.interp(x, deck[:, 0], deck[:, 1])
        sheet.polyline([(x, deck_y-width), (x, deck_y+width)], 'BULKHEAD')
        sheet.text(f'{x:.2f}', (x, deck_y-width-2*h), h*.7, centered=True)
    for y in (deck_y, plan_y):
        sheet.polyline([(xmin, y), (xmax, y)], 'CENTER')
    draft = dimensions['design_draft_m']
    sheet.polyline([(xmin, draft), (xmax, draft)], 'WATERLINES')
    sheet.text(f'T={draft:.3f} m', (xmax+2*h, draft), h*.8)
    sheet.dimension((0, 0), (dimensions['lbp_m'], 0), -6*h, 'LBP = <> m')
    sheet.text('X自AP向艏；平面图上方为左舷P。甲板图中的舱段名称表示下方空间投影。', (xmin, plan_y-beam/2-5*h))
    sheet.text('HOLD：货舱；WBT：边舱；DB：双层底；ENGINE_ROOM：机舱包络；PEAK：艏艉空间。',
               (xmin, plan_y-beam/2-7.5*h))
    sheet.text(SCOPE, (xmin, plan_y-beam/2-10*h))
    sheet.text('DXF模型空间1:1，单位mm；标注值单位m。', (xmin, plan_y-beam/2-12.5*h))
    if arrangement:
        draw_upper_deck(sheet, arrangement, np.array([0, deck_y]), np.zeros(2), dimensions['depth_m'], h)
        draw_machinery_schedule(sheet, arrangement, np.array([0, plan_y-beam/2-20*h]), h)
    sheet.save(out/'general_arrangement')


def run(ctx, drawing):
    spec = ctx.config.get('drawings', {}).get('arrangement')
    data = arrangement_data(ctx, spec) if spec else None
    if drawing['template']:
        draw_general_arrangement(Sheet, DrawingSlicer, ctx, drawing['template'], drawing['arrangement_z'], data)
    else:
        geometry = ctx.data[3]
        spaces = ctx.arrays(geometry['compartments_file'])
        general_arrangement(ctx.output(13), drawing['name'], geometry['dimensions'], geometry,
                            ctx.geometry(), spaces, drawing['slicers'], drawing['arrangement_z'], drawing['height'],
                            upperwork_parts(ctx), data)
    if not data:
        return {}
    out = ctx.output(13)
    arrangement_file = out/'arrangement.json'
    coverage_file = out/'crane_coverage.csv'
    save_json(arrangement_file, data)
    write_csv(coverage_file, data['cranes'])
    rooms_file = out/'rooms.csv'
    write_csv(rooms_file, data['rooms'])
    return dict(rooms_file=str(rooms_file), arrangement_file=str(arrangement_file), crane_coverage_file=str(coverage_file))
