"""13.4: 舱容图及模型满舱容积、容积重心表。"""
import numpy as np
from fsgy_surf.io.files import write_csv
from drawing_common import Sheet, DrawingSlicer, hull_deck, model_cut, block_layer
from template_common import load_template, style_sheet, drawing_title

PURPOSES = {'cargo':'货舱', 'ballast_water':'压载水', 'machinery':'机舱', 'unassigned':'未指定',
            'fresh_water':'淡水', 'fuel_oil':'燃油', 'diesel_oil':'柴油',
            'lubricating_oil':'滑油', 'service_liquid':'杂用液体', 'void':'空舱'}


def capacity_table(sheet,ctx,settings,scale,bottom_frame,detailed):
    x0,top=np.array(settings['table_origin'])*scale
    width=settings['table_width']*scale
    blocks=[b for b in ctx.data[3]['compartments'] if b['loadable'] or not detailed]
    fractions=np.array([.24,.18,.14,.14,.14,.16])
    xs=x0+np.r_[0,np.cumsum(fractions)]*width
    row_h=min(2.85*scale,(top-bottom_frame-12*scale)/(len(blocks)+1))
    bottom=top-row_h*(len(blocks)+1)
    for x in xs:sheet.polyline([(x,bottom),(x,top)],'GRID')
    for i in range(len(blocks)+2):sheet.polyline([(x0,top-i*row_h),(x0+width,top-i*row_h)],'GRID')
    rows=[['空间编号','净容积 m³','LCG m','TCG m','KG m','用途']]
    output=[]
    for b in blocks:
        cx,cy,cz=b['center_m']
        purpose=PURPOSES[b['purpose']]
        net = b.get('net_volume_m3', b['volume_m3'])
        rows.append([b['id'],f'{net:.1f}',f'{cx:.3f}',f'{cy:+.3f}' if abs(cy)>=.0005 else '0.000',f'{cz:.3f}',purpose])
        output.append(dict(id=b['id'],purpose=b['purpose'],volume_m3=b['volume_m3'],net_volume_m3=net,
                           LCG_m=cx,TCG_m=cy,KG_m=cz))
    for i,row in enumerate(rows):
        for j,text in enumerate(row):
            sheet.text(text,((xs[j]+xs[j+1])/2,top-(i+.73)*row_h),
                       min((.98 if i == 0 else .86)*scale,.47*row_h),centered=True,
                       layer='ANNOTATION' if i == 0 else 'TEXT')
    sheet.text('满舱净容积与容积重心',(x0,top+2*scale),1.15*scale)
    write_csv(ctx.output(13)/'capacity_plan.csv',output)


def draw_capacity_plan(sheet_class,slice_class,ctx,template,plan_z):
    settings=template['capacity_plan']
    dims=ctx.data[3]['dimensions'];beam=dims['beam_m']
    detailed = bool(ctx.config.get('compartments', {}).get('tanks'))
    scale=max(*ctx.data[3]['scale_xyz'],dims['loa_m']/ctx.data[1]['dimensions']['loa_m']);h=.95*scale
    sheet=sheet_class(h*.65);style_sheet(sheet,template)
    frame=np.array(settings['frame'])*scale
    if detailed:
        frame[1] -= 43*scale
    drawing_title(sheet, frame, ctx.config.get('name',ctx.case_dir.name), '舱容图', h)
    left=frame[0]+4*h
    profile=np.array(settings['profile_origin'])*scale
    plan=np.array(settings['plan_origin'])*scale
    bottom=np.array(settings['bottom_origin'])*scale
    bottom_z=ctx.data[3]['layout']['double_bottom_m']/2
    model_cut(sheet,slice_class,ctx,1,0,profile,h)
    model_cut(sheet,slice_class,ctx,2,plan_z,plan,h)
    model_cut(sheet,slice_class,ctx,2,bottom_z,bottom,h)
    if detailed:
        upper_z = dims['depth_m']*12.15/14.6
        upper = bottom+[0, -42*scale]
        model_cut(sheet,slice_class,ctx,2,upper_z,upper,h)
        sheet.text(f'上层油水舱水平剖面  Z={upper_z*1000:.0f} mm',
                   (left,upper[1]+beam/2+4.8*scale),h*1.1)
    deck=hull_deck(ctx)
    sheet.polyline(deck[:,[0,2]]+profile,'REF_3')
    deck_z=dims['depth_m']
    sheet.text('中纵剖面',(left,profile[1]+deck_z+4.1*scale),h*1.1)
    sheet.text(f'水平分舱剖面  Z={plan_z*1000:.0f} mm',(left,plan[1]+beam/2+4.8*scale),h*1.1)
    sheet.text(f'双层底水平剖面  Z={bottom_z*1000:.0f} mm',(left,bottom[1]+beam/2+4.8*scale),h*1.1)
    cargo=[b for b in ctx.data[3]['compartments'] if b['category']=='cargo']
    spaces=ctx.arrays(ctx.data[3]['compartments_file'])
    for tag,ident,at in zip(('A','B'),('HOLD_4' if detailed else 'HOLD_3','HOLD_1'),settings['section_origins']):
        block=next(b for b in cargo if b['id']==ident)
        x=(block['start_m']+block['end_m'])/2
        outer=slice_class(ctx.geometry()['outer_vertices'],ctx.geometry()['hydro_faces']).section(x)
        at=np.array(at)*scale
        sheet.curves(outer.boundary,at,'HULL')
        for b in ctx.data[3]['compartments']:
            if b['start_m']<x<b['end_m']:
                section=slice_class(spaces[b['id']+'_vertices'],spaces[b['id']+'_faces']).section(x)
                sheet.curves(section.boundary,at,block_layer(b))
        sheet.text(f'{tag}–{tag} 横剖面',at+[0,deck_z+2*scale],h,centered=True)
        sheet.text(f'{ident}  X={x*1000:.0f} mm',at+[0,-2.1*scale],h*.84,centered=True)
        for z, direction in ((deck_z, 1), (0, -1)):
            at_profile=profile+[x,z]
            sheet.polyline([at_profile,at_profile+[0,direction*1.45*scale]],'ANNOTATION')
            sheet.text(tag,at_profile+[.4*scale,direction*1.4*scale],h*.84,layer='ANNOTATION')
    capacity_table(sheet,ctx,settings,scale,frame[1],detailed)
    blocks = ctx.data[3]['compartments']
    if detailed:
        totals=[(name,sum(b['net_volume_m3'] for b in blocks if b['purpose']==purpose))
                for purpose,name in [('cargo','净货容'),('ballast_water','压载舱净容积'),('fuel_oil','燃油舱净容积')]]
    else:
        totals=[(name,sum(b['volume_m3'] for b in blocks if b['category']==category))
                for category,name in [('cargo','货舱合计'),('ballast','边舱合计'),('double_bottom','双层底空间合计')]]
    total_text='    '.join(f'{name} {value:.1f} m³' for name,value in totals)
    sheet.text(total_text,(left,frame[1]+8*scale),h)
    note = ('机舱与艏艉端包络供定位。舱容表统计独立装载舱室。平面图上方为左舷。' if detailed
            else '未细分空间按模型包络列示。平面图上方为左舷。')
    sheet.text(note,(left,frame[1]+3.5*scale),h*.84)
    sheet.save(ctx.output(13)/'capacity_plan')


def run(ctx, drawing):
    draw_capacity_plan(Sheet, DrawingSlicer, ctx, drawing['template'] or load_template('mother_35000'),
                       drawing['plan_z'])
    return dict(capacity_plan_file=str(ctx.output(13)/'capacity_plan.csv'))
