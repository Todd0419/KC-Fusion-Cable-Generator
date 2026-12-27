"""Initial turn controls in each board connector's local axes."""
import math
from .ports import need,sub,dot,cross

def fields(inputs):
    group=inputs.itemById('manualLeadOptions')
    return group.children.itemById if group else None

def form(inputs,C):
    group=inputs.addGroupCommandInput('manualLeadOptions','A／B 端起彎（選用）')
    group.isExpanded=False
    f=group.children
    f.addTextBoxCommandInput('leadHelp','','預設關閉，沿用自動走線。開啟後，拖箭頭或輸入直出長度；方向 0° 沿孔 1 往末孔，±90° 繞向兩側。',3,True)
    for key,straight in [('a',1.2),('b',1.4)]:
        label=key.upper()+' 端'
        f.addBoolValueInput('leadEnabled'+key,label+'手動起彎',True,'',False)
        distance=f.addDistanceValueCommandInput('leadStraight'+key,label+'直出 mm',C.ValueInput.createByReal(straight))
        distance.minimumValue=.4
        distance.maximumValue=9.5
        f.addStringValueInput('leadAngle'+key,label+'轉角 °','30')
        f.addStringValueInput('leadAzimuth'+key,label+'方向角 °','0')

def read(inputs,cfg):
    f=fields(inputs)
    if not f:return
    out={}
    for k in 'ab':
        if not f('leadEnabled'+k).value:continue
        d=f('leadStraight'+k)
        need(d.isValidExpression,k.upper()+' 端直出長度無效。')
        try:
            out[k]=dict(straight=round(10*d.value,8),angle=float(f('leadAngle'+k).value),
                        azimuth=float(f('leadAzimuth'+k).value))
        except ValueError:raise ValueError(k.upper()+' 端的轉角與方向角請填數字，不用加單位。') from None
    if out:cfg['lead_turns']=out

def restore(inputs,cfg):
    f=fields(inputs)
    if not f:return
    turns=cfg.get('lead_turns',{})
    for k,default in [('a',12),('b',14)]:
        old=turns.get(k,{})
        f('leadEnabled'+k).value=bool(old)
        f('leadStraight'+k).value=old.get('straight',default)/10
        f('leadAngle'+k).value=str(old.get('angle',30))
        f('leadAzimuth'+k).value=str(old.get('azimuth',0))

def controls(inputs,C,ends,cache):
    f=fields(inputs)
    if not f:return
    for i,k in enumerate('ab'):
        active=f('leadEnabled'+k).value
        field=f('leadStraight'+k)
        for name in ('leadStraight','leadAngle','leadAzimuth'):
            item=f(name+k)
            if item.isVisible!=active:item.isVisible=active
            if item.isEnabled!=active:item.isEnabled=active
        if not active or ends is None:
            cache.pop(k,None)
            continue
        p=ends[i]
        anchor=(tuple(p['center']),tuple(p['exit']))
        if cache.get(k)==anchor:continue
        try:
            if field.setManipulator(C.Point3D.create(*(v/10 for v in anchor[0])),
                                    C.Vector3D.create(*anchor[1])):
                cache[k]=anchor
        except Exception:
            # Numeric distance remains available if Fusion does not expose the arrow.
            pass

def seed(inputs,key,ends,prior,seeded):
    """First enable: use the known preview or point roughly toward the far end."""
    f=fields(inputs)
    if not f or not ends or key in seeded or not f('leadEnabled'+key).value:return
    if prior and prior['cfg'].get('lead_turns',{}).get(key):
        seeded.add(key)
        return
    i='ab'.index(key)
    e=ends[i]
    direction=sub(ends[1-i]['center'],e['center'])
    row=e['row']
    side=cross(row,e['exit'])
    u,v=dot(direction,row),dot(direction,side)
    if math.hypot(u,v)>1e-7:f('leadAzimuth'+key).value=str(round(math.degrees(math.atan2(v,u)),1))
    seeded.add(key)
