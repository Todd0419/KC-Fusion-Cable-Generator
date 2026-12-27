"""Two connector-local triads. Only explicit reconnect computes a bridge."""
import math
MAX_SEGMENTS=4
WORLD_AXES=((1.,0.,0.),(0.,1.,0.),(0.,0.,1.))
AX_COLORS=((241,92,104),(84,206,119),(91,160,255))
AX_SPACING=((0.,7.,3.),(4.,0.,8.),(8.,4.,0.))
from . import options
from . import ports as p

def create(inputs,C):
    box=inputs.addGroupCommandInput('tails42','整束尾端｜橘 A、藍 B')
    box.isVisible=False
    box.isExpanded=True
    f=box.children
    f.addBoolValueInput('cancel42','取消接線候選',False,'',False)
    f.addBoolValueInput('undo42','復原上次尾端拖動',False,'',False)
    f.addBoolValueInput('spread42','拉開 A／B 把手（僅顯示）',True,'',True)
    mode=f.addRadioButtonGroupCommandInput('handleMode49','操作把手')
    mode.listItems.add('移動｜組立 X／Y／Z（方向固定）',False,'')
    mode.listItems.add('轉向｜左右／上下（相對本段）',False,'')
    mode.listItems.add('沿線伸縮｜直段長度',True,'')
    for k in 'AB':
        f.addTextBoxCommandInput('bendInfo45'+k,'',k+'｜第 1 段',2,True)
        f.addTextBoxCommandInput('radiusInfo46'+k,'','',2,True)
        f.addTextBoxCommandInput('smoothInfo47'+k,'','',2,True)
        n=f.addDropDownCommandInput('smoothSpan47'+k,k+' 順線範圍',C.DropDownStyles.TextListDropDownStyle)
        n.listItems.add('最後 1 個接點',True,'')
        n.listItems.add('最後 2 個接點',False,'')
        for key,label in [('smoothTail47',' 預覽順線（不延長）'),('useTail47',' 採用候選'),('cancelTail47',' 取消候選'),('undoTail47',' 復原順線')]:
            f.addBoolValueInput(key+k,k+label,False,'',False).isVisible=False
        for key,label in [('lengthen46',' 預覽自動補長（固定尾點）'),('apply46',' 採用延長'),('applyAdd48',' 採用延長並加彎'),('cancel46',' 取消延長')]:
            f.addBoolValueInput(key+k,k+label,False,'',False).isVisible=False
        f.addBoolValueInput('addBend45'+k,k+' 自訂加彎',False,'',False)
        f.addBoolValueInput('removeBend45'+k,k+' 撤回上一彎',False,'',False)
        for j,t in enumerate(('尾端轉向（左右）','尾端轉向（上下）')):
            x=f.addAngleValueCommandInput('aim43'+k+str(j),k+' '+t,C.ValueInput.createByReal(0.))
            x.isVisible=False
        length=f.addDistanceValueCommandInput('along60'+k+'0',k+' 直段長度',C.ValueInput.createByReal(1.2))
        length.minimumValue=.1
        length.maximumValue=100.
        length.isVisible=False
        for j,t in enumerate('XYZ'):
            x=f.addDistanceValueCommandInput('world49'+k+str(j),f'{k} 組立 Δ{t}',C.ValueInput.createByReal(0.))
            x.minimumValue=-200.
            x.maximumValue=200.
            x.isVisible=False
    f.addBoolValueInput('old42','進階｜原有折點走線',True,'',False)

def reset(s):
    s.offset42=[[0.,0.],[0.,0.]]
    s.active42=False;s.undo42=[];s.preview42=None;s.last42=None;s.hit42=None;s.cache42={}
    s.focus42='';s.before42=None
    s.aim43=[[0.,0.],[0.,0.]];s.done43=[False,False];s.segment43=0
    s.bends45=[[],[]]
    s.report46={};s.offer46=None
    s.smooth47=None;s.undo47=[None,None]
    s.vias48=None;s.reroute48=False

def basis(e):
    return [e['row'],p.unit(p.cross(e['exit'],e['row'])),e['exit']]

def safe_angle(value):
    p.need(math.isfinite(value),'請輸入有效轉向角。')
    # An angle and its wrapped equivalent must yield exactly the same
    # orientation. Do not clamp away the rear half of the ring.
    return math.remainder(value,math.tau)

def axes_after(axes,yaw,pitch):
    if not yaw and not pitch:return axes
    r,v,u=axes
    heading=p.add([x*math.cos(yaw) for x in u],r,math.sin(yaw))
    right=p.unit(p.add([x*math.cos(yaw) for x in r],u,-math.sin(yaw)))
    out=p.unit(p.add([x*math.cos(pitch) for x in heading],v,math.sin(pitch)))
    return [right,p.unit(p.cross(out,right)),out]

def frozen(s,i):
    return getattr(s,'bends45',[[],[]])[i]

def current(s,i):
    return [*s.offset42[i],s.draft[0][i],*s.aim43[i]]

def restore_bends(data):
    result=data.get('bends45',[[],[]])
    p.need(isinstance(result,list) and len(result)==2,'尾端連續彎草稿格式有誤。')
    for side in result:
        p.need(isinstance(side,list) and len(side)<MAX_SEGMENTS,'尾端草稿最多四段。')
        for j,seg in enumerate(side):
            p.need(isinstance(seg,list) and len(seg)==5 and all(type(x) in (int,float) and math.isfinite(x) for x in seg)
                and (2.01 if j==0 else 1.)<seg[2]<=1000.
                and max(abs(seg[0]),abs(seg[1]))<=1000 and max(abs(seg[3]),abs(seg[4]))<=math.pi+1e-10,
                '尾端草稿座標或角度有誤。')
    return [[seg[:] for seg in side] for side in result]

def check_leg(seg,side,index):
    p.need(seg[2] > (2.01 if index==0 else 1.),
           f'{side} 第 {index+1} 段沿出線方向太短，請把該段尾端拉遠。')

def alter(s,i,adding,start_length=12.):
    if s.done43[i]:return
    saved=s.bends45[i]
    side='AB'[i]
    if adding:
        p.need(len(saved)<MAX_SEGMENTS-1,f'{side} 端已達四段。')
        active=current(s,i)
        check_leg(active,side,len(saved))
        saved.append(active)
        initial=[0.,0.,start_length,0.,0.]
    else:
        if not saved:return
        initial=saved.pop()
    s.offset42[i]=initial[:2]
    s.draft[0][i]=initial[2]
    s.aim43[i]=initial[3:]
    s.undo42[:]=[item for item in s.undo42 if item[0]!=i]
    s.cache42={k:v for k,v in s.cache42.items() if not (k.startswith(('aim43','world49','along60')) and k[-2]==side)}
    tween(s,i,False)

def leg(origin,axes,data,first=False):
    x,y,z,yaw,pitch=data
    r,v,u=axes
    start=p.add(origin,u,2.) if first else origin
    tip=p.add(p.add(p.add(origin,u,z),r,x),v,y)
    after=axes_after(axes,yaw,pitch)
    h=max(.001,(z-(2. if first else 0.))/3)
    return [start,p.add(start,u,h),p.add(tip,after[2],-h),tip],after

def stage(s,i):
    e=s.refs['AB'[i]][1]
    axes=basis(e)
    origin=e['center']
    for j,data in enumerate(frozen(s,i)):
        c,axes=leg(origin,axes,data,first=j==0)
        origin=c[-1]
    return origin,axes

def aim(s,i):
    return axes_after(stage(s,i)[1],*s.aim43[i])[2]

def tween(s,i,done):
    s.done43[i]=done
    s.focus42='AB'[i]
    s.preview42=None
    s.hit42=None

def segments(s):
    return [tail(s,0)[-1],*s.draft[1],tail(s,1)[-1]]

def segment_names(s):
    pts=['A 出線頭',*(f'中間點 {i+1}' for i in range(len(s.draft[1]))),'B 出線頭']
    return [f'{i+1}｜{a} → {b}' for i,(a,b) in enumerate(zip(pts,pts[1:]))]

def insert_on(s,extra,pts,i):
    p.need(0<=i<len(pts)-1 and len(extra)<4,'請選存在的中段，最多四個中間點。')
    p.need(math.dist(pts[i],pts[i+1])>=2.,'這段太短，無法插入必經點。')
    extra.insert(i,[(a+b)*.5 for a,b in zip(pts[i],pts[i+1])])
    s.segment43=i
    return i+2

def tail(s,i):
    e=s.refs['AB'[i]][1]
    origin,axes=stage(s,i)
    c,_=leg(origin,axes,current(s,i),first=not frozen(s,i))
    return [e['center'],*c]

def end_parts(s,i,validate=False):
    k='AB'[i]
    e=s.refs[k][1];origin=e['center'];axes=basis(e);u=axes[2]
    root=[origin,p.add(origin,u,2/3),p.add(origin,u,4/3),p.add(origin,u,2.)]
    result=[[k+' 根部',root]]
    for j,data in enumerate([*frozen(s,i),current(s,i)]):
        if validate:check_leg(data,k,j)
        c,axes=leg(origin,axes,data,first=j==0)
        result.append([f'{k} 散線端 第 {j+1} 段',c])
        origin=c[-1]
    return result

def trace(s,i):
    parts=end_parts(s,i)
    return [parts[0][1][0],*[q for name,c in parts[1:] for q in list(sample(c))[:-1]],parts[-1][1][-1]]

def angle_label(s,i):
    if mode60(s)==2 and not straight60(s,i):
        return f"{'AB'[i]}｜第 {len(frozen(s,i))+1} 段已有彎形，請切到轉向、XYZ 或新增直段。"
    yaw,pitch=(math.degrees(v) for v in s.aim43[i])
    y,pitch=(0.0 if abs(v)<.05 else v for v in (yaw,pitch))
    return f"{'AB'[i]}｜第 {len(frozen(s,i))+1} 段 · 實際左右 {y:+.0f}°／上下 {pitch:+.0f}°"

def sample(c):
    for j in range(25):
        t=j/24;u=1-t
        yield [u**3*a+3*t*u*u*b+3*t*t*u*d+t**3*e for a,b,d,e in zip(*c)]

def sync_angle(field,target):
    # The model stores signed radians. A wrapped value (e.g. 350°)
    # represents -10° and must not be written back on every refresh.
    current=field.value
    if field.isValidExpression and math.isfinite(current) and abs(math.remainder(current-target,math.tau))<=1e-8:
        return
    candidates=(target,target % math.tau) if target<0 else (target,)
    for value in candidates:
        try:
            field.value=value
            if field.isValidExpression and abs(math.remainder(field.value-target,math.tau))<=1e-8:
                return
        except RuntimeError as exc:
            if 'minimum and maximum value range' not in str(exc):raise
    # Do not silently preview a different angle from the one in the model.
    raise ValueError('Fusion 無法回填轉向角。請重編該端後拖動轉向環。')

def mode60(s):
    f=s.inputs.itemById('tails42').children.itemById
    item=f('handleMode49').selectedItem
    return item.index if item is not None else 0

def moving49(s):
    return mode60(s)==0

def straight60(s,i):
    return (all(abs(v)<=1e-9 for v in s.offset42[i])
            and all(abs(v)<=1e-12 for v in s.aim43[i]))

def resize60(s,i,mm):
    p.need(not s.done43[i] and straight60(s,i),'僅可伸縮未固定的直段。')
    p.need(math.isfinite(mm) and mm<=1000.,'超出尾端可拖範圍。')
    check_leg([0,0,mm],'AB'[i],len(frozen(s,i)))
    return [*s.offset42[i],mm]

def displacement49(s,i):
    # Offsets are measured from the active segment base; orientation is the
    # top-level design axes, never the connector or camera axes.
    origin,axes=stage(s,i)
    return p.sub(tail(s,i)[-1],origin)

def world_to_local49(s,i,j,value):
    offset=displacement49(s,i)
    offset[j]=value
    _,axes=stage(s,i)
    xyz=[p.dot(offset,v) for v in axes]
    p.need(all(math.isfinite(v) and abs(v)<=1000. for v in xyz),'超出尾端可拖範圍。')
    return xyz

def shifted49(s,i,q,spread):
    return p.add(q,WORLD_AXES[0],(-14. if i==0 else 14.) if spread else 0.)

def anchor49(s,i,j,q,spread):
    base=shifted49(s,i,q,spread)
    # Different perpendicular offsets; the native arrow's line remains
    # strictly parallel to the displayed assembly axis.
    return p.add(base,AX_SPACING[j],(-1. if i==0 else 1.))

def controls(s,key,C):
    f=s.inputs.itemById('tails42').children.itemById
    move=moving49(s)
    for i,k in enumerate('AB'):
        if s.done43[i]:continue
        axes=stage(s,i)[1];q=tail(s,i)[-1]
        spread=f('spread42').value
        shift=shifted49(s,i,q,spread)
        if mode60(s)==2:
            if not straight60(s,i):continue
            name='along60'+k+'0'
            field=f(name)
            if key==name:continue
            origin=shifted49(s,i,stage(s,i)[0],spread)
            axis=axes[2]
            value=s.draft[0][i]
            if not field.isValidExpression or abs(field.value*10-value)>1e-8:
                field.value=value/10
            sig=(len(frozen(s,i)),*origin,*axis)
            if s.cache42.get(name)!=sig:
                p.need(field.setManipulator(C.Point3D.create(*(v/10 for v in origin)),
                                            C.Vector3D.create(*axis)),'沿線把手定位失敗')
                s.cache42[name]=sig
        elif move:
            for j,value in enumerate(displacement49(s,i)):
                name='world49'+k+str(j);x=f(name)
                axis=WORLD_AXES[j]
                origin=p.add(anchor49(s,i,j,q,spread),axis,-value)
                sig=tuple(round(v,8) for v in [*origin,*axis])
                if key!=name:
                    try:
                        if not x.isValidExpression or abs(x.value*10-value)>1e-7:x.value=value/10
                        if s.cache42.get(name)!=sig:
                            p.need(x.setManipulator(C.Point3D.create(*(v/10 for v in origin)),
                                                   C.Vector3D.create(*axis)),'尾端箭頭定位失敗')
                            s.cache42[name]=sig
                    except Exception as exc:
                        raise ValueError(f"{k} 端組立 {'XYZ'[j]} 箭頭｜{exc}") from exc
        else:
            r,v,u=axes
            yaw=s.aim43[i][0]
            heading=p.add([a*math.cos(yaw) for a in u],r,math.sin(yaw))
            for j,(axis,side) in enumerate(((u,r),(heading,v))):
                name='aim43'+k+str(j);x=f(name)
                center=p.add(shift,side,5. if j==0 else -5.)
                sig=tuple(round(t,8) for t in [*center,*axis,*side])
                if key!=name:
                    try:
                        if s.cache42.get(name)!=sig:
                            p.need(x.setManipulator(C.Point3D.create(*(w/10 for w in center)),C.Vector3D.create(*axis),
                                                   C.Vector3D.create(*side)),'無法定位尾端轉向環')
                            s.cache42[name]=sig
                        sync_angle(x,s.aim43[i][j])
                    except Exception as exc:
                        raise ValueError(f"{k} 端{'左右' if j==0 else '上下'}轉向環｜{exc}") from exc

def parts(s,validate=True):
    a,b=(end_parts(s,i,validate=validate) for i in range(2))
    pts=[a[-1][1][-1],*s.draft[1],b[-1][1][-1]]
    dirs=[aim(s,0)]
    for i,q in enumerate(pts[1:-1],1):
        dirs.append(p.unit(p.sub(pts[i+1],pts[i-1])))
    dirs.append([-v for v in aim(s,1)])
    out=a[:]
    for i,(q,r) in enumerate(zip(pts,pts[1:])):
        dist=math.dist(q,r);tag=f'中段 {i+1}（跨距 {dist:.2f} mm）'
        p.need(dist>=1,tag+'不足 1 mm，請分開相鄰點。')
        axis=p.unit(p.sub(r,q));u,v=dirs[i:i+2]
        h=dist*(.62 if max(abs(p.dot(axis,x)) for x in (u,v))<.1 else 1/3)
        out.append([tag,[q,p.add(q,u,h),p.add(r,v,-h),r]])
    return out+[[k,c[::-1]] for k,c in reversed(b)]

def limits(s):
    g=s.inputs.itemById
    p.need(not g('layoutMode').value or g('quickStatic').value,'其他試畫請用進階折點模式。')
    fields=options.fields(s.inputs).itemById
    flex=float(fields('flex').value);jacket=float(fields('min_r').value)
    p.need(math.isfinite(flex) and math.isfinite(jacket) and min(flex,jacket)>0,'半徑必須是正數。')
    if g('quickStatic').value:
        p.need(flex==6 and jacket==10,'實測樣品不能混用自訂半徑。')
        return 1.85,7.05,None
    from .staged import cable_key
    profile=cable_key(s.inputs)
    return *p.route_r(profile,flex,jacket),profile

def calculate(s):
    flex,jacket,profile=limits(s)
    edited=edit_parts28(s)
    saved=getattr(s,'seam50',None)
    if edited is not None:
        use=edited
    else:
        raw=parts(s,validate=not (saved and saved.get('edit28')))
        use=saved['parts'] if saved and saved.get('source')==raw else parts(s) if saved and saved.get('edit28') else raw
    return s.calc.solve(dict(side='tails42',parts=use,static=False,flex=flex,jacket=jacket,route_material=profile,draft=True))

def edit_basis28(parts,locks=()):
    from copy import deepcopy
    parts=deepcopy(parts)
    middle=[i for i,(name,_) in enumerate(parts) if name.startswith('中段 ')]
    p.need(0<len(middle)<=5 and middle==list(range(middle[0],middle[-1]+1)),
           '這條路徑沒有可編輯的連續中段。')
    return parts,middle,[parts[i][1][3][:] for i in middle[:-1]],frozenset(locks)

def insert_on_route29(s,slot,t):
    _,middle,knots,locks=s.seam_edit28
    p.need(len(knots)<4 and 0<=slot<len(middle) and .2<=t<=.8,'無法在這一段放點。')
    parts=edit_parts28(s)
    i=middle[slot]
    name,(a,b,c,d)=parts[i]
    lerp=lambda x,y:[(1-t)*u+t*v for u,v in zip(x,y)]
    ab,bc,cd=lerp(a,b),lerp(b,c),lerp(c,d)
    left,right=lerp(ab,bc),lerp(bc,cd)
    q=lerp(left,right)
    p.need(min(math.dist(a,q),math.dist(q,d))>=1.,'位置太靠近相鄰點，請改選這段的中央。')
    parts[i:i+1]=[[name,[a,ab,left,q]],[f'中段 局部 {len(knots)+1}｜{i+1}',[q,right,cd,d]]]
    return edit_basis28(parts,[n+(n>slot) for n in locks])

def edit_parts28(s):
    if not getattr(s,'seam_edit28',None):return None
    from copy import deepcopy
    base,middle,knots,_=s.seam_edit28
    p.need(len(knots)==len(s.draft[1]),'順線編輯點不一致，請重新開啟。')
    shifts=[[0.,0.,0.]]+[p.sub(q,a) for q,a in zip(s.draft[1],knots)]+[[0.,0.,0.]]
    parts=deepcopy(base)
    for j,i in enumerate(middle):
        c=base[i][1]
        if any(shifts[j]) or any(shifts[j+1]):
            parts[i][1]=[p.add(q,v) for q,v in zip(c,[shifts[j]]*2+[shifts[j+1]]*2)]
    return parts

def point(c,t):
    u=1-t
    return [u**3*a+3*t*u*u*b+3*t*t*u*d+t**3*e for a,b,d,e in zip(*c)]

def live_peak(c):
    # Drag feedback is local and lightweight. The worker rechecks confirmation
    # at its usual dense resolution; this sample grid is not a certification.
    d=[p.sub(b,a) for a,b in zip(c,c[1:])]
    e=[p.sub(b,a) for a,b in zip(d,d[1:])]
    def curv(t):
        u=1-t
        v=[3*(u*u*a+2*u*t*b+t*t*c) for a,b,c in zip(*d)]
        speed=math.hypot(*v)
        if speed<1e-6:return math.inf
        w=[6*(u*a+t*b) for a,b in zip(*e)]
        return math.hypot(*p.cross(v,w))/speed**3
    n=64
    ts=[j/n for j in range(n+1)]
    ks=[curv(t) for t in ts]
    candidates=[(ks[0],0.),(ks[-1],1.)]
    for j in range(1,n):
        if ks[j]>1e-10 and ks[j]>=ks[j-1] and ks[j]>=ks[j+1]:
            lo,hi=ts[j-1],ts[j+1]
            for _ in range(12):
                x=(2*lo+hi)/3;y=(lo+2*hi)/3
                if curv(x)<curv(y):lo=x
                else:hi=y
            peak=(lo+hi)/2
            candidates.extend(((curv(peak),peak),(ks[j],ts[j])))
    k,t=max(candidates)
    return (math.inf if k<1e-10 else 1/k),t

def live_r(s):
    limit,_,_=limits(s)
    s.report46={}
    for i,k in enumerate('AB'):
        for j,(name,c) in enumerate(end_parts(s,i)[1:],1):
            radius,at=live_peak(c)
            active=j==len(frozen(s,i))+1
            item=dict(index=j,radius=radius,at=at,limit=limit,curve=c,active=active)
            if k not in s.report46 or (not active and radius<limit and s.report46[k]['radius']>=limit):
                s.report46[k]=item
            elif active and s.report46[k]['radius']>=limit:
                s.report46[k]=item
        # If an earlier bend already fails, point to that bend rather than
        # inviting the user to change the last one and leave the issue behind.
    return s.report46

def exact_radius(s,parts):
    return s.calc.solve(dict(side='tailR46',parts=parts))['radius']

def validate_end(s,i,all_segments):
    side='AB'[i]
    limit,_,_=limits(s)
    parts=end_parts(s,i,validate=True)
    for name,c in (parts[1:] if all_segments else parts[-1:]):
        value=exact_radius(s,[[name,c]])
        p.need(value is None or value>=limit,
               f'{name} R {value:.3f} mm，需 R {limit:g} mm。' if value is not None else side)
    return True

def preview_fixed(s,i,extend):
    p.need(not s.done43[i],'請先重編該端。')
    old=chain(s,i)
    p.need(len(old)<MAX_SEGMENTS,'尾端已達四段，請先撤回一彎。')
    origin,axes=stage(s,i)
    name,control=end_parts(s,i,validate=True)[-1]
    limit=limits(s)[0]
    radius=exact_radius(s,[[name,control]])
    if extend:
        p.need(radius is not None and radius<limit,'這一彎不需要補長。')
    else:
        p.need(radius is not None,'這一段是直線，不需要順線。')
    result=s.calc.solve(dict(side='fixedTail51',origin=origin,axes=axes,first=len(old)==1,
                             control=control,limit=limit,extend=extend))
    check=[]; pos=origin;frame=axes
    new=old[:-1]+result['data']
    p.need(len(result['data'])==2,'候選格式錯誤，未改原線。')
    for j,data in enumerate(result['data'],len(old)-1):
        check_leg(data,'AB'[i],j)
        c,frame=leg(pos,frame,data,first=j==0)
        check.append(c);pos=c[-1]
    p.need(all(math.dist(a,b)<1e-6 for ca,cb in zip(check,result['parts']) for a,b in zip(ca,cb)) and
           math.dist(pos,control[-1])<1e-7 and math.dist(frame[2],aim(s,i))<1e-7,
           '候選沒有回到原尾點或方向，未改原線。')
    s.smooth47=dict(i=i,old=old,new=new,parts=check,limit=limit,extend=extend,
                    delta=result['length']-result['old_length'])
    s.offer46=None
    s.focus42='AB'[i]


def add_checked(s,i):
    p.need(not s.done43[i] and len(frozen(s,i))<MAX_SEGMENTS-1,'請先重編該端，或撤回最後一彎。')
    # A tight bend is editable construction geometry, not an error at this stage.
    alter(s,i,True,2.)
    return True


def restart_middle(s,keep=False):
    # Old guide points were tied to the previous draft. Park them instead of
    # quietly using them to pull the new tail back toward the old route.
    lengths,extra,selected=s.draft
    if extra and not keep:
        s.vias48=([q[:] for q in extra],selected,s.segment43)
        s.draft=(lengths,[],0)
    s.last42=None
    s.history27.clear()
    s.segment43=min(s.segment43,len(s.draft[1])) if keep else 0
    s.reroute48=True

def restore_middle(s):
    p.need(s.vias48 is not None and not s.draft[1],'請先移除新排的中間點，再恢復既有點。')
    old,selected,seg=s.vias48
    s.draft=(s.draft[0],[q[:] for q in old],min(selected,len(old)+1))
    s.segment43=min(seg,len(old))
    s.vias48=None
    s.reroute48=False

def chain(s,i):
    return [*[v[:] for v in frozen(s,i)],current(s,i)]

def set_chain(s,i,data):
    s.bends45[i]=[d[:] for d in data[:-1]]
    x,y,z,a,b=data[-1]
    s.offset42[i]=[x,y]
    s.draft[0][i]=z
    s.aim43[i]=[a,b]
    s.undo42[:]=[item for item in s.undo42 if item[0]!=i]
    s.cache42={}
    tween(s,i,False)

def try_smooth(s,i,wanted):
    p.need(not s.done43[i],'請先重編該端。')
    old=chain(s,i)
    count=min(wanted,len(old)-1)
    p.need(count>0,'至少先用「尾端加一彎」建立一個接點。')
    idx=len(old)-1-count
    e=s.refs['AB'[i]][1]
    origin=e['center'];axes=basis(e)
    for j,data in enumerate(old[:idx]):
        c,axes=leg(origin,axes,data,first=j==0)
        origin=c[-1]
    all_parts=end_parts(s,i,validate=True)
    controls=[c for name,c in all_parts[idx+1:]]
    limit=limits(s)[0]
    result=s.calc.solve(dict(side='tailSmooth47',origin=origin,axes=axes,first=idx==0,parts=controls,limit=limit))
    # Independently reconstruct what Fusion will use after adopting the offer.
    p0=origin;a0=axes;check=[]
    for j,data in enumerate(result['data'],idx):
        c,a0=leg(p0,a0,data,first=j==0);check.append(c);p0=c[-1]
    p.need(len(check)==count+1 and all(math.dist(a,b)<1e-6 for ca,cb in zip(check,result['parts'])
          for a,b in zip(ca,cb)) and math.dist(check[-1][-1],controls[-1][-1])<1e-7 and
          math.dist(p.unit(p.sub(check[-1][-1],check[-1][-2])),aim(s,i))<1e-7,
          '順線回傳與原接點資料不符，未改原線。')
    s.smooth47=dict(i=i,old=old,new=old[:idx]+result['data'],parts=check,limit=limit,
                    maximum=result['max_move'],count=count)
    s.offer46=None
    s.focus42='AB'[i]

def adopt_smooth(s,i):
    q=s.smooth47
    p.need(q and q['i']==i and not s.done43[i] and q['old']==chain(s,i) and
           q['limit']==limits(s)[0],'原線路或 R 已變，請重新預覽。')
    set_chain(s,i,q['new'])
    s.undo47[i]=(q['new'],q['old'])
    s.smooth47=None

def undo_smooth(s,i):
    saved=s.undo47[i]
    p.need(saved and not s.done43[i] and saved[0]==chain(s,i),'該段已另行修改，不能直接復原順線。')
    set_chain(s,i,saved[1])
    s.undo47[i]=None
    s.smooth47=None

def render(s,lines):
    f=s.inputs.itemById('tails42').children.itemById
    if s.last42:lines(s.last42,(168,170,180),True)
    if not s.draft[1]:
        for i in (0,1):
            q=tail(s,i)[-1];r=s.last42[1 if not i else -2] if s.last42 and len(s.last42)==4 else None
            if r and math.dist(q,r)>.001:lines([q,r],(175,160,201),True)
    if s.preview42:lines(s.preview42['path'],(50,220,170),True)
    if s.hit42:lines(s.hit42,(255,35,45),True)
    for report in s.report46.values():
        if report['radius']<report['limit']:
            lo=max(0.,report['at']-.09);hi=min(1.,report['at']+.09)
            lines([point(report['curve'],lo+(hi-lo)*j/12) for j in range(13)],(255,35,45),True)
    if s.smooth47:
        for c in s.smooth47['parts']:lines([point(c,j/96.) for j in range(97)],(40,235,190),True)
    pts=segments(s);i=s.segment43
    if 0<=i<len(pts)-1 and not s.preview42:lines(pts[i:i+2],(250,222,87),True)
    for i,k in enumerate('AB'):
        e=s.refs[k][1];r,v,u=basis(e);q=trace(s,i)
        rgb=((255,155,32),(55,174,255))[i]
        adv=s.inputs.itemById('endAdvanced').children.itemById
        pins=p.parse_map(adv('map_'+k.lower()).value)
        if adv('reverse_'+k.lower()).value:pins=[e['count']+1-n for n in pins]
        p.need(len(set(pins))==6 and min(pins)>=1 and max(pins)<=e['count'],k+' 端請選六個有效孔位。')
        for n in pins:
            dx=(n-(e['count']+1)/2)*1.25
            lines([p.add(pos,r,dx) for pos in q],rgb,True)
        for name,c in end_parts(s,i)[1:-1]:
            joint=c[-1]
            lines([p.add(joint,r,-2.),p.add(joint,r,2.)],rgb)
        tip=q[-1]
        if not s.done43[i] and moving49(s):
            for j,axis in enumerate(WORLD_AXES):
                anchor=anchor49(s,i,j,tip,f('spread42').value)
                lines([tip,anchor],AX_COLORS[j],True)
        elif not s.done43[i] and f('spread42').value:
            lines([tip,shifted49(s,i,tip,True)],rgb,True)
        lines([tip,p.add(tip,aim(s,i),5.)],rgb,True)


def labels(s,C,F,group):
    if not hasattr(s,'labels42'):s.labels42={}
    def mark(key,text,where,size):
        mat=C.Matrix3D.create()
        mat.translation=C.Vector3D.create(*(x/10 for x in where))
        label=s.labels42.get(key)
        if label is None or not label.isValid:
            label=group.addText(text,'Arial',size,mat)
            s.labels42[key]=label
            label.isSelectable=False
        label.transform=mat
        label.formattedText=text
        label.billBoarding=F.CustomGraphicsBillBoard.create(C.Point3D.create(0,0,0))
        label.isVisible=True
    for i,k in enumerate('AB'):
        try:
            q=trace(s,i);tail_tip=q[-1]
            length=sum(math.dist(x,y) for x,y in zip(q,q[1:]))
            f=s.inputs.itemById('tails42').children.itemById
            tip=p.add(tail_tip,basis(s.refs[k][1])[1],5 if not i else -5)
            mark(k,f'{k} ~{length:.1f} mm',tip,.18)
            if not s.done43[i] and moving49(s):
                for j,axis in enumerate(WORLD_AXES):
                    anchor=anchor49(s,i,j,tail_tip,f('spread42').value)
                    mark(k+str(j),k+' '+'XYZ'[j],p.add(anchor,axis,3.5),.15)
        except Exception:
            continue
