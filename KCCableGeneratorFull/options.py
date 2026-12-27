"""Routing and appearance fields. Point values in root assembly mm."""
import adsk.core as C
from . import model as m, ports as p
from .ports import need

DEFAULTS=dict(od=4.1,wire=.7,space=1.,flex=6.,min_r=10.)
ACTION_KEYS=('appendVia','deleteVia','takeVia')
AXES=('moveX','moveY','moveZ')
def fields(inputs):
    return inputs.itemById('routeOptions').children

def form(inputs,editing,route_label='必經點、最短路徑與避障'):
    group=inputs.addGroupCommandInput('routeOptions',route_label)
    group.isExpanded=False
    f=group.children
    f.addBoolValueInput('shortest','搜尋最短可行路徑，允許分線轉彎',True,'',False)
    f.addTextBoxCommandInput('viaHelp','','總長與偏移設 0。依 A → B 排列。可選圓邊中心或頂點，也可直接輸入組立 XYZ（mm）。',3,True)
    f.addStringValueInput('via','必經點（分號分隔）','')
    f.addStringValueInput('pointXYZ','新點 X,Y,Z','')
    f.addStringValueInput('pointIndex','微調或插刪序號','')
    for key in AXES:
        handle=f.addDistanceValueCommandInput(key,'沿 '+key[-1]+' 微調',C.ValueInput.createByReal(0.))
        handle.isVisible=False
        handle.isEnabled=False
        handle.minimumValue=-50.
        handle.maximumValue=50.
    f.addBoolValueInput('appendVia','按序號插入 XYZ',False,'',False)
    f.addBoolValueInput('deleteVia','刪除該序號的點',False,'',False)
    pick=f.addSelectionInput('viaPick','選取位置','選圓形邊或實體頂點，再按加入')
    pick.isUseCurrentSelections=False
    need(pick.addSelectionFilter('CircularEdges') and pick.addSelectionFilter('Vertices')
         and pick.setSelectionLimits(0,1),'無法設定必經點選取。')
    f.addBoolValueInput('takeVia','加入選取位置',False,'',False)
    bodies=f.addSelectionInput('obstacles','自動繞過','請只選要避開的實體，使用組立軸向外框')
    bodies.isUseCurrentSelections=False
    need(bodies.addSelectionFilter('SolidBodies') and bodies.setSelectionLimits(0,24),'無法設定避障選取。')
    if editing:
        f.addBoolValueInput('clearBoxes','清除原避障清單（新選取會取代原清單）',True,'',False)
    for key,title in [('space','避障間隙 mm'),('min_r','外被模型試算 R mm'),('flex','單芯模型試算 R mm')]:
        f.addStringValueInput(key,title,str(DEFAULTS[key]))
    group=inputs.addGroupCommandInput('custom','名稱、外徑與線色')
    group.isExpanded=False
    f=group.children
    for key,title,value in [('label','名稱',''),('od','外被外徑 mm','4.1'),('wire','單芯外徑 mm','0.7'),
            ('jacket','外被色碼','30353D'),('palette','芯線色碼（六色）',','.join(m.COLORS[k] for k in p.IDS[:6]))]:
        f.addStringValueInput(key,title,value)

def points(text):
    if not text.strip():return []
    try:
        result=[[float(x) for x in q.split(',')] for q in text.replace('，',',').replace('；',';').strip().strip(';').split(';')]
    except ValueError:raise ValueError('座標格式例如 10,20,30;15,80,45')
    need(all(len(q)==3 and all(abs(x)<=1e6 for x in q) for q in result),'每點需要三個有效座標。')
    return result

def serialize(items):
    return '; '.join(','.join(str(x) for x in q) for q in items)

def change(inputs,key):
    f=fields(inputs).itemById
    items=points(f('via').value)
    deleting=key=='deleteVia'
    try:index=int(f('pointIndex').value.strip() or len(items)+int(not deleting))-1
    except ValueError:raise ValueError('序號請填 1 起算的整數。')
    need(0<=index<len(items)+int(not deleting),'序號超出目前點數。')
    if deleting:items.pop(index)
    else:
        need(len(items)<24,'最多 24 個必經點。')
        if key=='takeVia':
            pick=f('viaPick')
            need(pick.selectionCount==1,'請先選取圓邊或頂點。')
            geom=pick.selection(0).entity.geometry
            circle=C.Circle3D.cast(geom)
            point=m.xyz(circle.center if circle else C.Point3D.cast(geom))
            pick.clearSelection()
        else:
            pts=points(f('pointXYZ').value)
            need(len(pts)==1,'請輸入一組 XYZ。')
            point=pts[0]
        items.insert(index,point)
    f('via').value=serialize(items)
    f('pointXYZ').value=''
    f('pointIndex').value='' if deleting else str(index+1)

def move_point(inputs,live,key):
    f=fields(inputs).itemById
    items=points(f('via').value)
    idx=f('pointIndex').value.strip()
    i=int(idx)-1 if idx.isdigit() and len(idx)<4 else -1
    if not 0<=i<len(items):
        live.point=None
        return
    if key in AXES:
        need(live.point and i==live.point[0],'請重新輸入必經點序號。')
        need(all(f(k).isValidExpression for k in AXES),'微調距離無效。')
        items[i]=[round(v+10*f(k).value,8) for v,k in zip(live.point[1],AXES)]
        f('via').value=serialize(items)
    else:
        live.point=(i,items[i])
        for k in AXES:f(k).value=0.
    for j,k in enumerate(AXES):
        handle=f(k)
        handle.isVisible=True
        origin=[x/10 for x in items[i]]
        origin[j]=live.point[1][j]/10
        need(handle.setManipulator(C.Point3D.create(*origin),C.Vector3D.create(*(float(j==n) for n in range(3)))),
             '無法建立必經點箭頭。')
        handle.isEnabled=True

def hide_point(inputs,live):
    live.point=None
    f=fields(inputs).itemById
    for k in AXES:
        f(k).isEnabled=False
        f(k).isVisible=False

def restore(inputs,cfg):
    if not inputs.itemById('routeOptions'):return
    f=fields(inputs).itemById
    f('shortest').value=cfg.get('shortest',False)
    f('via').value=serialize(cfg.get('via',[]))
    f('pointIndex').value=f('pointXYZ').value=''
    f('clearBoxes').value=False
    for key in ('viaPick','obstacles'):
        if f(key).selectionCount:f(key).clearSelection()
    g=inputs.itemById('custom').children.itemById
    for key,v in DEFAULTS.items():
        (g if key in ('od','wire') else f)(key).value=str(cfg.get(key,v))
    g('jacket').value=cfg.get('jacket',m.COLORS['Jacket'])
    g('palette').value=','.join(cfg.get('palette',[m.COLORS[k] for k in p.IDS[:6]]))
    g('label').value=cfg.get('label','')

def read(inputs,cfg,prior):
    if not inputs.itemById('routeOptions'):return
    f=fields(inputs).itemById
    g=inputs.itemById('custom').children.itemById
    if f('shortest').value:cfg['shortest']=True
    via=points(f('via').value)
    if via:cfg['via']=via
    for key,default in DEFAULTS.items():
        field=(g if key in ('wire','od') else f)(key)
        try:v=float(field.value)
        except ValueError:raise ValueError('外徑、間隙及半徑請填 mm 數值。')
        if v!=default:cfg[key]=v
    if prior and 'cable_type' in prior['cfg']:
        key=prior['cfg']['cable_type']
        spec=p.check_cable(key)
        cfg['cable_type']=key if all(cfg.get(k,DEFAULTS[k])==spec[k] for k in ('od','wire')) else 'custom'
    label=g('label').value.strip()
    if label:cfg['label']=label
    color=g('jacket').value.strip().lstrip('#').upper()
    if color!=m.COLORS['Jacket']:cfg['jacket']=color
    colors=[c.strip().lstrip('#').upper() for c in g('palette').value.replace('，',',').split(',')]
    if colors!=[m.COLORS[k] for k in p.IDS[:6]]:cfg['palette']=colors
    sel=f('obstacles')
    refs=[]
    if sel.selectionCount:
        for i in range(sel.selectionCount):
            obj=sel.selection(i).entity
            ctx=obj.assemblyContext
            need(not ctx or not m.attr(ctx,'cable'),'請勿選取輕量線束本身作為障礙。')
            refs.append([obj.entityToken,ctx.entityToken if ctx else None])
    elif prior and not f('clearBoxes').value:refs=prior['cfg'].get('avoid',[])
    if refs:
        cfg['avoid']=refs
        cfg['boxes']=m.obstacle_boxes(m.F.Design.cast(C.Application.get().activeProduct),refs)
