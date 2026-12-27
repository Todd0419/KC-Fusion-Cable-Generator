"""Constrained four-span refit pilot. Existing routing is the fallback."""
from functools import lru_cache
import math
import numpy as np
from path_first import Curve
from seam50 import metrics
from ports import validate, jacket_limit, core_limit
from bend import Assembly
from deviation_guard import certify

def try_refit(job,locked,max_extra):
    offset_limit=.5
    import time
    deadline=time.monotonic()+3.
    from scipy.optimize import minimize
    cfg=job['cfg']
    ref=Curve(cfg['path_lock'])
    labels=ref.labels
    if len(labels)!=4 or not all(k.startswith('中段') for k in labels[1:3]):
        return None
    a,b=cfg['a'],cfg['b']
    jr,cr=jacket_limit(cfg),core_limit(cfg)
    g=np.linspace(0,1,65)
    M=np.array([(1-g)**3,3*g*(1-g)**2,3*g*g*(1-g),g**3]).T
    target=M@ref.ctrl
    old,at=metrics(ref.ctrl,a,b,jr,cr,g)
    if at is None or old[0]<=1 or not all(map(math.isfinite,old)):return None
    c=ref.ctrl
    point=c[1,3]
    fixed=any(np.linalg.norm(point-q)<1e-6 for q in locked)
    v=np.stack([c[1,1]-c[1,0],point-c[1,2],c[2,1]-point,c[2,3]-c[2,2]])
    norm=np.linalg.norm(v,axis=1)
    if np.min(norm)<.1:return None
    u,v1,v2,w=v/norm[:,None]
    if v1@v2<.999999:return None
    if min((c[1,3]-c[1,0])@u,(c[2,3]-c[2,0])@w)<.1:return None
    cap=float(max_extra)+.001
    @lru_cache(maxsize=1024)
    def evaluate(x):
        if time.monotonic()>deadline:raise TimeoutError
        d1,d2,d3,d4,dx,dy,dz=x
        delta=np.array([dx,dy,dz])
        c=ref.ctrl.copy()
        c[1,1]+=d1*u;c[1,2]+=delta-d2*v1;c[1,3]+=delta
        c[2,0]+=delta;c[2,1]+=delta+d3*v2;c[2,2]-=d4*w
        L=sum(float(np.trapezoid(np.linalg.norm(Curve.eval(p,g)[1],axis=1),g)) for p in c)
        met,_=metrics(c,a,b,jr,cr,g)
        displacement=np.linalg.norm(M@c-target,axis=-1)
        return c,L,np.maximum(0.,np.array(met[1:])),displacement
    def cost(x):
        _,L,_,D=evaluate(tuple(x))
        return float(np.mean(D*D)+.01*(L-ref.length)**2)
    def bounds(x):
        c,L,r,D=evaluate(tuple(x))
        return np.r_[.995-np.minimum(r,1e5),L-a-b-10,ref.length+cap-L,3.-D.max()]
    try:
        opt=minimize(cost,np.zeros(7),method='SLSQP',
            bounds=[(max(.1-h,-9.),min(20.,max(2.,h*2))) for h in norm]+[(-3.,3.) if not fixed else (0.,0.)]*3,
            constraints=[dict(type='ineq',fun=bounds)],options=dict(maxiter=40,ftol=1e-7))
        if not np.all(np.isfinite(opt.x)) or np.min(bounds(opt.x)) < -1e-6:return None
        c,_,_,D=evaluate(tuple(opt.x))
        parts=[[name,q.tolist()] for name,q in zip(labels,c)]
        drift=certify(cfg["path_lock"],parts,offset_limit)
        if drift is None:return None
        q=Curve(parts)
        delta=q.length-ref.length
        if delta>cap or min(q.length-a-b,10.)<10:return None
        q.check(a,q.length-b,jr)
        q.check(0,q.length,cr)
        final=dict(cfg,path_lock=parts)
        validate(final,job['ends'])
        Assembly(dict(job,cfg=final))
    except (ValueError,TimeoutError,FloatingPointError):return None
    _,after=metrics(c,a,b,jr,cr,q.grid)
    if after is None:return None
    return dict(before=at,options=[dict(parts=parts,after=after,path=q.at(np.linspace(0,q.length,257))[0].tolist(),
        length=q.length,delta=delta,shift=drift['bound_mm'],drift=drift,whole=True,jacket_ok=True,edited=0,solver='scipy_slsqp')])
