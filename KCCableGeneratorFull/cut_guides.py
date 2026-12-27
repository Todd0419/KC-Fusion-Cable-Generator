'''Connector-local, draggable jacket cuts. Distances in the input API are cm.'''
import math,json
from . import ports as p

DEFAULTS=((0,40,4),(0,40,4))
AXES=('L','U','S')
DIRECTIONS=('自動：沿目前走線','直出 U+','沿腳位 L+','沿腳位 L−','往側面 S+','往側面 S−')
DIR_KEYS=(None,'U+','L+','L-','S+','S-')

def direction_field(inputs,C,k):
    field=inputs.addDropDownCommandInput('cutDir'+k,k.upper()+' 活動端接合方向',
                                         C.DropDownStyles.TextListDropDownStyle)
    for i,label in enumerate(DIRECTIONS):
        field.listItems.add(label,i==0,'')
    field.tooltip='沿各端朝接合點前進的切向。兩端接合時箭頭應相向。'
    return field

def aim_fields(inputs,C,k):
    inputs.addBoolValueInput('aimOn'+k,k.upper()+' 微調方向（位置不變）',True,'',False)
    for name,label in zip(('aimTilt','aimSide'),('上下偏角','左右偏角')):
        try:
            f=inputs.addAngleValueCommandInput(name+k,k.upper()+' '+label,C.ValueInput.createByReal(0.))
        except RuntimeError:
            f=inputs.itemById(name+k)
        if f is None:
            inputs.addStringValueInput(name+k,k.upper()+' '+label+'（度）','0')
            f=inputs.itemById(name+k)
        f.isVisible=f.isEnabled=False

def local_axes(port):
    return (port['row'],port['exit'],p.cross(port['row'],port['exit']))

def world(port,q,point=False):
    v=port['center'] if point else [0.,0.,0.]
    for a,n in zip(local_axes(port),q):v=p.add(v,a,n)
    return v

def aim_controls(f,k,port,guided=False):
    on=f('aimOn'+k)
    drawing=bool(f('sketch'+k) and f('sketch'+k).value)
    on.isVisible=port is not None and not drawing
    active=port is not None and (drawing or on.value)
    for name in ('aimTilt','aimSide'):
        field=f(name+k)
        field.isVisible=field.isEnabled=active and guided

def aim_manipulators(C,f,k,port,g,cache,drawing=False):
    if not drawing and not f('aimOn'+k).value:
        for name in ('aimTilt','aimSide'):cache.pop(name+k,None)
        return
    origin=world(port,g['cut'],True)
    tilt,side,_=p.cut_frame(g)
    success=True
    for name,plane in zip(('aimTilt','aimSide'),(tilt,side)):
        frame=(*origin,*[v for line in plane for v in world(port,line)])
        if cache.get(name+k)==frame:continue
        o=C.Point3D.create(*(v/10 for v in origin))
        x,y=(C.Vector3D.create(*world(port,v)) for v in plane)
        handle=getattr(f(name+k),'setManipulator',None)
        try:ok=bool(handle and handle(o,x,y))
        except RuntimeError:ok=False
        if ok:cache[name+k]=frame
        else:success=False
    aim_controls(f,k,port,True)
    return success

def fields(inputs):
    group=inputs.itemById('cutGuides')
    return group.children.itemById if group else None

def form(inputs,C):
    g=inputs.addGroupCommandInput('cutGuides','A／B 剝口導引（拖箭頭）')
    g.isExpanded=False
    f=g.children
    f.addTextBoxCommandInput('cutHelp','','先保留直出，再拖三支箭頭調外被剝口。L 沿腳位、U 朝出線方向、S 朝側面。導引點選填：每點 L,U,S（mm），多點用分號分開，按出線順序，最多三點。',4,True)
    f.addBoolValueInput('shortJump','套用同板短跳線預設',False,'',False)
    for k,d in zip('ab',DEFAULTS):
        tag=k.upper()
        f.addBoolValueInput('cutOn'+k,tag+' 端使用剝口導引',True,'',False)
        f.addStringValueInput('cutFan'+k,tag+' 轉彎中收束（留白關閉）','')
        f.addBoolValueInput('cutFold'+k,tag+' U 型折返（沿 −U）',True,'',False)
        f.addStringValueInput('cutStraight'+k,tag+' 束軸直出／U 底深度 mm','18')
        f.addStringValueInput('cutPinStraight'+k,tag+' 孔後不彎 mm','3')
        for axis,v in zip(AXES,d):
            field=f.addDistanceValueCommandInput('cut'+axis+k,tag+' 剝口 '+axis+' mm',C.ValueInput.createByReal(v/10))
            field.minimumValue=-12.
            field.maximumValue=12.
        direction_field(f,C,k)
        aim_fields(f,C,k)
        f.addStringValueInput('cutNodeDirs'+k,tag+' 轉折方向記錄','')
        f.itemById('cutNodeDirs'+k).isVisible=False
        f.addStringValueInput('cutVia'+k,tag+' 導引點 L,U,S','')
        f.addStringValueInput('cutGather'+k,tag+' 彎後收束長 mm（留白關閉）','')
        f.itemById('cutVia'+k).tooltip='一點 x,y,z；多點用分號分開'
    f.addTextBoxCommandInput('cutReport','','',7,True)

def short_preset(ends):
    p.need(ends and p.dot(ends[0]['exit'],ends[1]['exit'])>.95,'短跳線預設用於兩端朝同方向出線。')
    result={}
    for i,k in enumerate('ab'):
        e=ends[i]
        delta=p.sub(ends[1-i]['center'],e['center'])
        row=p.dot(delta,e['row'])
        p.need(abs(row)>=8,'兩端沿腳位方向太近；請自行配置剝口。')
        result[k]=dict(straight=20,pin_straight=3,cut=[0,24,0],via=[])
    return result

def fold_guide(g,depth):
    p.need(not g.get('direction') and not g.get('aim'),
           'U 型折返固定朝 −U。請把外被接續方向的朝向改回自動並將偏角歸零，或關閉折返。')
    p.need(not g.get('via') and not g.get('fan'),'U 型折返不能與導引點或逐芯收束編號並用。')
    return dict(g,fold=True,straight=depth,gather=g.get('gather',12.))

def one(f,k,autostraight=False):
    if not f('cutOn'+k).value:return None
    axes=[f('cut'+axis+k) for axis in AXES]
    p.need(all(x.isValidExpression for x in axes),k.upper()+' 剝口距離有誤。')
    try:
        land=float(f('cutPinStraight'+k).value)
        raw_straight=f('cutStraight'+k).value.strip()
        if autostraight and not raw_straight:
            s=max(land+4,min(20.,10*axes[1].value-4.))
        else:s=float(raw_straight)
        raw=f('cutVia'+k).value.replace('；',';').replace('，',',')
        gather_input=f('cutGather'+k)
        gather=float(gather_input.value.strip()) if gather_input and gather_input.value.strip() else 0.
        via=[[float(v) for v in segment.split(',')] for line in raw.splitlines()
             for segment in line.split(';') if segment.strip()]
    except ValueError:raise ValueError(k.upper()+' 端直出與導引點請填 mm 數字。') from None
    g=dict(straight=s,pin_straight=land,cut=[round(x.value*10,8) for x in axes],via=via)
    field=f('cutDir'+k)
    way=DIR_KEYS[field.selectedItem.index] if field and field.selectedItem else None
    if way:g['direction']=way
    if f('aimOn'+k).value:
        angles=[f(name+k) for name in ('aimTilt','aimSide')]
        p.need(all(getattr(q,'isValidExpression',True) for q in angles),k.upper()+' 所選點偏角有誤。')
        try:
            values=[float(q.value) if isinstance(q.value,str) else math.degrees(q.value) for q in angles]
        except ValueError:
            raise ValueError(k.upper()+' 所選點偏角請輸入 −45 至 +45 度。') from None
        values=[round((v+180.)%360.-180.,8) for v in values]
        p.need(all(math.isfinite(v) and abs(v)<=45. for v in values),k.upper()+' 所選點偏角請輸入 −45 至 +45 度。')
        if any(values):g['aim']=values
    fan=None if autostraight else f('cutFan'+k)
    if fan and fan.value.strip():
        p.need(not via and not gather,'轉彎中收束不能同時使用導引點或彎後收束。')
        g['fan']=int(fan.value.strip())
    elif gather or way in DIR_KEYS[2:]:g['gather']=gather or 10.
    if not autostraight and via and f('cutNodeDirs'+k).value:
        g['node_dirs']=json.loads(f('cutNodeDirs'+k).value)
        p.need(len(g['node_dirs'])==len(via),'轉折數已變更，請使用逐段出線重新指定方向。')
    if not autostraight and f('cutFold'+k).value:return fold_guide(g,s)
    return g

def read(inputs,cfg):
    f=fields(inputs)
    if not f:return
    guides={k:v for k in 'ab' if (v:=one(f,k)) is not None}
    if guides:cfg['lead_guides']=guides

def restore(inputs,cfg):
    f=fields(inputs)
    if not f:return
    for k,d in zip('ab',DEFAULTS):
        v=cfg.get('lead_guides',{}).get(k)
        f('cutOn'+k).value=bool(v)
        v=v or dict(straight=18,cut=d,via=[])
        f('cutFold'+k).value=v.get('fold',False)
        f('cutFan'+k).value=str(v.get('fan',''))
        f('cutStraight'+k).value=str(v['straight'])
        f('cutPinStraight'+k).value=str(v.get('pin_straight',3))
        f('cutNodeDirs'+k).value=json.dumps(v['node_dirs']) if 'node_dirs' in v else ''
        f('cutVia'+k).value='; '.join(','.join(map(str,q)) for q in v['via'])
        f('aimOn'+k).value=bool(v.get('aim'))
        for name,x in zip(('aimTilt','aimSide'),v.get('aim',[0.,0.])):
            field=f(name+k)
            field.value=str(x) if isinstance(field.value,str) else math.radians(x)
        f('cutDir'+k).listItems.item(DIR_KEYS.index(v.get('direction'))).isSelected=True
        f('cutGather'+k).value=str(v['gather']) if 'gather' in v else ''
        for a,x in zip(AXES,v['cut']):f('cut'+a+k).value=x/10

def endpoint_handles(C,f,k,port,cache,root=None):
    """Keep the current-value points coincident without rebasing the dragged axis."""
    fields=[f('cut'+a+k) for a in AXES]
    key='endpoint'+k
    if port is None:
        cache.pop(key,None)
        return False
    if not all(w.isValidExpression and math.isfinite(w.value) for w in fields):
        cache.pop(key,None)
        return False
    distances=[round(w.value*10,8) for w in fields]
    axes=local_axes(port)
    stored=cache.setdefault(key,{})
    for i,(field,axis) in enumerate(zip(fields,axes)):
        if root and (i!=1 or root=='ray'):continue
        # Zero just this coordinate. Using the other two directly avoids
        # cancellation when dragging and keeps the active handle stationary.
        coords=distances.copy()
        coords[i]=0.
        origin=world(port,coords,True)
        signature=(*origin,*axis)
        if stored.get(i)==signature:continue
        point=C.Point3D.create(*(v/10 for v in origin))
        if not field.setManipulator(point,C.Vector3D.create(*axis)):
            cache.pop(key,None)
            return False
        stored[i]=signature
    return True

def controls(inputs,C,ends,cache,f=None,quick=False,root_modes=None):
    f=f or fields(inputs)
    if not f:return
    unavailable=[]
    for i,k in enumerate('ab'):
        active=f('cutOn'+k).value
        legacy=inputs.itemById('advanced')
        if legacy:
            w=legacy.children.itemById(k)
            if w and w.isEnabled==active:w.isEnabled=not active
        visible=active and (not quick or (ends is not None and ends[i] is not None))
        if quick:
            try:
                root=(root_modes or {}).get(k)
                ready=endpoint_handles(C,f,k,ends[i] if visible else None,cache,root)
            except RuntimeError:
                cache.pop('endpoint'+k,None)
                ready=False
            for name in ('cutL','cutU','cutS','cutDir'):
                w=f(name+k)
                if root and (name in ('cutL','cutS') or (name=='cutU' and root=='ray')):
                    if w.isVisible:w.isVisible=False
                    if w.isEnabled:w.isEnabled=False
                    continue
                if name=='cutDir':
                    menu=f('node'+k)
                    inside=bool(visible and f('sketch'+k).value and menu.selectedItem and menu.selectedItem.index)
                    f('nextDir'+k).isVisible=inside
                    w.isVisible=visible and not inside
                    continue
                # Leave an invalid expression editable so it can be corrected.
                enabled=visible and (ready or name=='cutDir' or not w.isValidExpression)
                if w.isEnabled!=enabled:w.isEnabled=enabled
                if w.isVisible!=visible:w.isVisible=visible
            if visible and not ready:unavailable.append(k.upper())
            continue
        targets=('cutFold','cutFan','cutStraight','cutPinStraight','cutL','cutU','cutS','cutVia','cutGather')
        if not quick:
            aim_controls(f,k,ends[i] if visible and ends else None)
            if visible and ends and f('aimOn'+k).value:
                aim_manipulators(C,f,k,ends[i],one(f,k),cache)
        for field in (*targets,'cutDir'):
            w=f(field+k)
            if w.isVisible!=visible:w.isVisible=visible
            if w.isEnabled!=visible:w.isEnabled=visible
        if not active or ends is None:
            cache.pop('cut'+k,None)
            continue
        e=ends[i]
        if e is None:
            cache.pop('cut'+k,None)
            continue
        dirs=[e['row'],e['exit'],p.cross(e['row'],e['exit'])]
        anchor=(*e['center'],*dirs[0],*dirs[1])
        if cache.get('cut'+k)==anchor:continue
        o=C.Point3D.create(*(v/10 for v in e['center']))
        try:
            if all(f('cut'+a+k).setManipulator(o,C.Vector3D.create(*axis)) for a,axis in zip(AXES,dirs)):
                cache['cut'+k]=anchor
        except Exception:pass
    return unavailable

def show(inputs,data=None,minimum=6.):
    f=fields(inputs)
    if not f:return
    rows=[]
    for k,v in zip('AB',(data or {}).get('guide_details',[])):
        rows.append(f"{k} 區 L1（模型中心展開） {v['length']:.2f} mm")
        rows.append('　'.join(f"{c['pin']}孔 {c['length']:.2f}" for c in v['cores']))
        alerts=[f"{c['pin']}孔 R{c['radius']:.1f}" for c in v['cores']
                if c['radius'] is not None and c['radius']<minimum]
        if alerts:rows.append('轉彎低於設定（手動導引端不可生成）：'+'、'.join(alerts))
    if rows:rows.append('芯線長度由接頭出線面至剝口；不含端子壓接剝皮與加工餘量。')
    field=f('cutReport')
    field.isVisible=bool(rows)
    field.text='\n'.join(rows)
