"""Refit adjoining handles without moving endpoint or pinned waypoint positions."""
import math
import numpy as np
from path_first import Curve
from ports import need

def metrics(ctrl,a,b,jacket,core,grid):
    s0=0.
    jk=pk=0.
    marks=[]
    for i,c in enumerate(ctrl):
        xyz,d,dd=Curve.eval(c,grid)
        speed=np.linalg.norm(d,axis=1)
        if np.min(speed)<1e-6:return (math.inf,)*3,None
        k=np.linalg.norm(np.cross(d,dd),axis=1)/speed**3
        s=s0+np.r_[0.,np.cumsum((speed[1:]+speed[:-1])/(2*(len(grid)-1)))]
        s0=s[-1];marks.append((s,k,xyz))
        pk=max(pk,float(k.max()))
    end=s0-b
    if end-a<10:return (math.inf,)*3,None
    point=None
    for i,(s,k,_) in enumerate(marks):
        if s[0]>end or s[-1]<a:continue
        x=np.r_[a if s[0]<a else s[0],s[(s>=a)&(s<=end)],min(end,s[-1])]
        t=np.interp(x,s,grid)
        xyz,d,dd=Curve.eval(ctrl[i],t)
        r=np.linalg.norm(np.cross(d,dd),axis=1)/np.linalg.norm(d,axis=1)**3
        im=int(r.argmax())
        if r[im]>jk:
            jk=float(r[im]);point=dict(index=i,at=float(x[im]),point=xyz[im].tolist(),radius=float(1/jk))
    return (max(jk*jacket,pk*core),jk*jacket,pk*core),point

def refit(req):
    parts=req['parts'];c=Curve(parts);orig=c.ctrl
    a,b=map(float,req['cuts']);jr,cr=map(float,(req['jacket'],req['core']))
    need(14<=min(a,b) and max(a,b)<=100 and c.length-a-b>=10,'先讓兩端剝長在 14–100 mm，並保留至少 10 mm 外被。')
    grid=np.linspace(0,1,129)
    view=np.linspace(0,1,41)
    matrix=np.stack([(1-view)**3,3*view*(1-view)**2,3*view**2*(1-view),view**3],axis=1)
    dims=[]
    for i in range(1,len(parts)-1):
        # Never edit connector roots/straight legs, and never invent new anchors.
        if c.peak[i].max()<1e-7:continue
        dims.extend([(i,1,0),(i,2,3)])
    need(dims,'沒有可順的曲線接縫。')
    before,m0=metrics(orig,a,b,jr,cr,c.grid)
    need(m0 is not None,'這段外被沒有需要重算的彎。')
    def make(x):
        v=orig.copy()
        for (i,j,k),u in zip(dims,x):v[i,j]=orig[i,k]+u*(orig[i,j]-orig[i,k])
        return v
    def eval_score(x):
        v=make(x)
        delta=float(np.linalg.norm(matrix@(v-orig),axis=2).max())
        if delta>3.:return (math.inf,)*4
        m,_=metrics(v,a,b,jr,cr,grid)
        return (max(m[0],1.),m[1]+.65*m[2]+.19*delta,delta,m[1])
    options=[]
    for step,reverse in ((.22,False),(.35,True),(.5,False)):
        x=np.ones(len(dims))
        for q in (step,step/2,step/4):
            for cycle in range(3):
                changed=False
                for j in (range(len(x)-1,-1,-1) if reverse else range(len(x))):
                    best=x;cost=eval_score(x)
                    for shift in (-q,q):
                        y=x.copy();y[j]+=shift
                        if not .58<=y[j]<=2.05:continue
                        ny=eval_score(y)
                        if ny<cost:best=y;cost=ny
                    if best is not x:x=best;changed=True
                if not changed:break
            options.append(x.copy())
    ranked=sorted(options,key=eval_score)
    out=[]
    for x in ranked:
        v=make(x);m,mark=metrics(v,a,b,jr,cr,c.grid)
        if mark is None or m[1]>=before[1]-.002 or m[2]>max(1.,before[2]+.001):continue
        delta=float(np.linalg.norm(matrix@(v-orig),axis=2).max())
        if delta>3 or any(np.max(np.abs(v-np.asarray([row[1] for row in z['parts']])))<1e-5 for z in out):continue
        nv=[[name,co.tolist()] for (name,_),co in zip(parts,v)]
        cv=Curve(nv)
        out.append(dict(parts=nv,after=mark,shift=delta,
                        path=cv.at(np.linspace(0,cv.length,257))[0].tolist(),
                        length=cv.length,jacket_ok=m[1]<=1.))
    need(out,'沒有找到能改善外被又保留原本出線方向的候選。原路徑未變更。')
    return dict(before=m0,options=out)


def suggest(req):
    from bend import Assembly,CoreRadiusError
    from ports import jacket_limit,core_limit,validate
    job=req['job'];cfg=job['cfg'];parts=cfg['path_lock']
    validate(cfg,job['ends'])
    a,b=cfg['a'],cfg['b'];jr,cr=jacket_limit(cfg),core_limit(cfg)
    def check(path):
        trial=dict(cfg,path_lock=path)
        validate(trial,job['ends'])
        return Assembly(dict(job,cfg=trial))
    try:
        check(parts)
    except CoreRadiusError as exc:
        mark=getattr(exc,'location',None)
    except ValueError:
        mark=None
    else:
        mark=None
    if not mark or mark['side'] not in ('A','B'):
        return refit(dict(parts=parts,cuts=(a,b),jacket=jr,core=cr))
    c=Curve(parts);original=c.ctrl
    need(14<=min(a,b) and max(a,b)<=100 and c.length-a-b>=10,
         '先讓兩端剝長在 14–100 mm，並保留至少 10 mm 外被。')
    # Only refit the marked curved span, or an immediate neighbour if
    # the projected point is near a seam. Keep all anchors and tangents.
    i=mark['index'];root=1 if mark['side']=='A' else 2
    order=(i,i+1,i-1) if root==1 else (i,i-1,i+1)
    t=np.linspace(0,1,97)
    _,before=metrics(original,a,b,jr,cr,c.grid)
    for k in order:
        if not 0<k<len(parts)-1 or c.peak[k].max()<1.e-7:continue
        for h,factors in ((root,(1.2,1.4,1.6,1.8,2.0,.85)),
                          (3-root,(1.2,1.4,1.6,.85))):
            anchor=0 if h==1 else 3
            for factor in factors:
                v=original.copy()
                v[k,h]=v[k,anchor]+factor*(v[k,h]-v[k,anchor])
                shift=float(np.linalg.norm(Curve.eval(v[k],t)[0]-Curve.eval(original[k],t)[0],axis=1).max())
                if shift>3:continue
                path=[[name,ctrl.tolist()] for (name,_),ctrl in zip(parts,v)]
                q=Curve(path)
                if q.length-a-b<10:continue
                try:
                    q.check(a,q.length-b,jr)
                    check(path)
                except ValueError:
                    continue
                _,after=metrics(v,a,b,jr,cr,q.grid)
                if after is None:continue
                return dict(before=mark,options=[dict(parts=path,after=after,
                    shift=shift,path=q.at(np.linspace(0,q.length,257))[0].tolist(),
                    length=q.length,jacket_ok=True,core_fix=True,jacket_before=before['radius'])])
    raise ValueError(f"{mark['key']}（{mark['label']}）沒有找到同時通過外被、單芯與間隙的局部候選。原路徑未變更。")
