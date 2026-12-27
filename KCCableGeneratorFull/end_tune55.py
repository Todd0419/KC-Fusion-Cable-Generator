"""Edit the adopted Bezier chain directly. Coordinates in assembly mm."""
from copy import deepcopy
import math
from . import ports as p

AXES=((1,0,0),(0,1,0),(0,0,1))
FIELDS=('end55X','end55Y','end55Z','end55Run','end55Finish')
BUTTONS=('end55Left','end55Right','end55Up','end55Down')

def form(inputs,C):
    pick=inputs.addDropDownCommandInput('end55Pick','微調已採用路線',C.DropDownStyles.TextListDropDownStyle)
    pick.listItems.add('中段控制點',True,'')
    pick.isVisible=False
    for key,label in zip(FIELDS,('A 座標 ΔX','A 座標 ΔY','A 座標 ΔZ','起彎切線長','收彎切線長')):
        f=inputs.addDistanceValueCommandInput(key,label,C.ValueInput.createByReal(0.1))
        f.minimumValue=.001 if key in FIELDS[3:] else -20.
        f.maximumValue=20.
        f.isVisible=False
    for k,label in zip((*BUTTONS,'end55Undo'),('左轉 5°','右轉 5°','上轉 5°','下轉 5°','還原本次端部微調')):
        inputs.addBoolValueInput(k,label,False,'',False).isVisible=False

def choices(basis):
    parts,mid,_,_=basis
    return [(side,j) for side,indices in [('A',range(1,mid[0])),('B',range(len(parts)-2,mid[-1],-1))]
            for j in indices if parts[j][0].startswith(side+' 散線端')]

def begin(s):
    pick=s.inputs.itemById('end55Pick')
    s.end55busy=True
    try:
        s.end55choices=choices(s.seam_edit28)
        s.end55initial=deepcopy(s.seam_edit28[0])
        s.end55sel=None
        pick.listItems.clear()
        pick.listItems.add('中段控制點',True,'')
        for side,j in s.end55choices:
            pick.listItems.add(s.seam_edit28[0][j][0],False,'')
    finally:s.end55busy=False

def oriented(parts,sel):
    side,j=sel
    step=1 if side=='A' else -1
    return parts[j][1][::step],parts[j+step][1][::step]

def change(parts,sel,delta=None,run=None,turn=None,finish=None):
    side,j=sel
    step=1 if side=='A' else -1
    out=deepcopy(parts)
    c,n=oriented(out,sel)
    p.need(math.dist(c[3],n[0])<1e-6,'轉折不連續，請重新採用路線。')
    if delta is not None:
        for pair in [(c,2),(c,3),(n,0),(n,1)]:
            a,i=pair
            a[i]=p.add(a[i],delta)
    if run is not None:
        p.need(.01<=run<=200,'切線長需介於 0.01 與 200 mm。')
        c[1]=p.add(c[0],p.unit(p.sub(c[1],c[0])),run)
    if finish is not None:
        p.need(.01<=finish<=200,'收彎切線長需介於 0.01 與 200 mm。')
        c[2]=p.add(c[3],p.unit(p.sub(c[2],c[3])),finish)
    if turn is not None:
        v=p.unit(p.sub(c[3],c[2]))
        right=p.unit(p.cross(v,AXES[2] if abs(v[2])<.98 else AXES[1]))
        axis=right if turn<2 else p.cross(right,v)
        angle=math.radians((-5,5,5,-5)[turn])
        target=p.add([x*math.cos(angle) for x in v],axis,math.sin(angle))
        c[2]=p.add(c[3],target,-math.dist(c[3],c[2]))
        n[1]=p.add(n[0],target,math.dist(n[1],n[0]))
    p.need(all(math.dist(x[0],x[3])>=1 and all(math.isfinite(z) for q in x for z in q)
               for x in (c,n)),'相鄰轉折不足 1 mm，請拉開。')
    out[j][1]=c[::step]
    out[j+step][1]=n[::step]
    return out

def show(s,editing):
    g=s.inputs.itemById
    g('end55Pick').isVisible=editing
    for k in (*FIELDS,*BUTTONS,'end55Undo'):
        g(k).isVisible=bool(editing and getattr(s,'end55sel',None))

def axes(s):
    a=s.refs['A'][1]
    return (p.unit(a['row']),p.unit(p.cross(a['exit'],a['row'])),p.unit(a['exit']))

def bind(s,C,skip=None):
    g=s.inputs.itemById
    c,_=oriented(s.seam_edit28[0],s.end55sel)
    direction=p.unit(p.sub(c[1],c[0]))
    for i,k in enumerate(FIELDS):
        if k==skip:continue
        q=g(k)
        if i<3:
            axis=axes(s)[i]
            value=p.dot(p.sub(c[3],s.end55origin),axis)
            anchor=p.add(c[3],axis,-value)
        elif i==3:axis,value,anchor=direction,math.dist(c[1],c[0]),c[0]
        else:axis,value,anchor=p.unit(p.sub(c[2],c[3])),math.dist(c[2],c[3]),c[3]
        q.value=value/10
        p.need(q.setManipulator(C.Point3D.create(*(v/10 for v in anchor)),C.Vector3D.create(*axis)),'端部箭頭定位失敗。')

def handle(s,key,C):
    if not s.seam_edit28 or s.fixed_path() or getattr(s,'end55busy',False):return
    g=s.inputs.itemById
    if not g(key).isVisible:return
    s.end55busy=True
    try:
        parts,mid,pts,locks=s.seam_edit28
        if key=='end55Pick':
            item=g(key).selectedItem
            if item is None:return
            s.end55sel=s.end55choices[item.index-1] if item.index else None
            if s.end55sel:
                s.end55origin=oriented(parts,s.end55sel)[0][3][:]
                show(s,True)
                bind(s,C)
        elif s.end55sel:
            sel=s.end55sel
            if key=='end55Undo':
                new=deepcopy(s.end55initial)
                s.end55origin=oriented(new,sel)[0][3][:]
            elif key in BUTTONS:new=change(parts,sel,turn=BUTTONS.index(key))
            elif key in FIELDS:
                f=g(key)
                p.need(f.isValidExpression and math.isfinite(f.value),'請填有效距離。')
                if key=='end55Run':new=change(parts,sel,run=f.value*10)
                elif key=='end55Finish':new=change(parts,sel,finish=f.value*10)
                else:
                    i=FIELDS.index(key)
                    axis=axes(s)[i]
                    move=f.value*10-p.dot(p.sub(oriented(parts,sel)[0][3],s.end55origin),axis)
                    delta=[v*move for v in axis]
                    new=change(parts,sel,delta=delta)
            else:return
            s.seam_edit28=new,mid,pts,locks
            s.preview42=s.verified=s.hit42=None
            s.draft_dirty=True
            s.focus42=sel[0]
            bind(s,C,key)
        s._update('redraw')
    except Exception as exc:
        s.preview42=s.verified=None
        g('summary').text='未通過微調，請核對後重驗：'+str(exc)
    finally:s.end55busy=False
