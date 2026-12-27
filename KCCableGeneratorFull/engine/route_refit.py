"""One bounded joint search, followed by repair targeted at the failing core."""
from itertools import product
from time import monotonic
import numpy as np
from bend import Assembly, CoreRadiusError
from path_first import Curve
from ports import validate
from seam50 import metrics

def candidates(job,base,seed,cap,jr,cr):
    """Yield models in no-growth / limited-growth order, with all drawn anchors fixed."""
    cfg=job['cfg']; a,b=cfg['a'],cfg['b']; ref=base.ctrl
    if seed.shape!=ref.shape or len(ref)<4:return
    deadline=monotonic()+27.
    original=base.at(np.linspace(0,base.length,129))[0]
    joins=np.arange(1,len(ref)-2)
    # A seeded, repeatable local search. No file/model-specific waypoints.
    rng=np.random.default_rng(196)
    grid=np.linspace(0,1,81)
    t=grid
    M=np.array([(1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3]).T
    D=3*np.array([-(1-t)**2,(1-t)**2-2*t*(1-t),2*t*(1-t)-t*t,t*t]).T
    DD=6*np.array([1-t,-2+3*t,1-3*t,t]).T
    target=M@ref
    def unit(x):return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1.e-10)
    def evaluate(c,budget):
        pos=M@c;v=D@c;dd=DD@c
        speed=np.maximum(np.linalg.norm(v,axis=-1),1.e-8)
        K=np.linalg.norm(np.cross(v,dd),axis=-1)/speed**3
        arc=np.cumsum((speed[...,1:]+speed[...,:-1])/(2*(len(grid)-1)),axis=-1)
        arc=np.concatenate((np.zeros_like(arc[...,:1]),arc),axis=-1)
        ends=np.cumsum(arc[...,-1],axis=-1)
        total=ends[...,-1]
        station=arc+np.concatenate((np.zeros_like(ends[...,:1]),ends[...,:-1]),axis=-1)[...,None]
        covered=(station>=a)&(station<=total[:,None,None]-b)
        k1=K.max((1,2))*cr;k2=np.where(covered,K,0).max((1,2))*jr
        drift=np.linalg.norm(pos-target,axis=-1).max((1,2))
        obj=80*(np.maximum(k1-.92,0)**2+np.maximum(k2-.92,0)**2)
        obj+=4*np.maximum(drift-3,0)**2+5*np.maximum(total-base.length-budget,0)**2
        obj+=.045*np.mean((pos-target)**2,axis=(1,2,3))+.04*np.maximum(total-base.length,0)+.10*(k1+k2)
        return obj,k1,k2,total,drift
    def centerline(budget):
        beam=np.stack([seed,ref]);archive=[]
        for step in range(160):
            if step%8==0 and monotonic()>deadline:break
            par=beam[np.repeat(np.arange(len(beam)),28)].copy()
            keys=rng.integers(len(joins)+2,size=len(par));f=max(.035,.32*(.978**step))
            for i,k in enumerate(joins):
                idx=np.flatnonzero(keys==i)
                if not len(idx):continue
                q=ref[k,3];lv=q-par[idx,k,2];rv=par[idx,k+1,1]-q
                u=unit(unit(lv)+unit(rv)+rng.normal(0,f*1.8,size=lv.shape))
                fac=np.exp(rng.normal(0,f,size=(len(idx),2)))
                par[idx,k,2]=q-u*np.linalg.norm(lv,axis=-1)[:,None]*fac[:,0,None]
                par[idx,k+1,1]=q+u*np.linalg.norm(rv,axis=-1)[:,None]*fac[:,1,None]
            for i,k,h,e in ((len(joins),1,1,0),(len(joins)+1,-2,2,3)):
                idx=np.flatnonzero(keys==i)
                par[idx,k,h]=par[idx,k,e]+(par[idx,k,h]-par[idx,k,e])*np.exp(rng.normal(0,f,size=(len(idx),1)))
            c=np.concatenate((beam,par));order=np.argsort(evaluate(c,budget)[0])
            beam=c[order[:8]]
            if step%25==0 or step==159:archive.extend(beam)
        if not archive:return
        pool=np.array(archive);obj,k1,k2,length,drift=evaluate(pool,budget)
        seen=set()
        for i in np.argsort(obj):
            if max(k1[i],k2[i])>1.005 or drift[i]>3.001 or length[i]-base.length>budget+.01:continue
            signature=pool[i].round(4).tobytes()
            if signature in seen:continue
            seen.add(signature);yield pool[i]
    def check(c,budget):
        parts=[[n,v.tolist()] for n,v in zip(base.labels,c)]
        q=Curve(parts)
        if q.length-a-b<10 or q.length-base.length>budget+1.e-7:return
        q.check(0,q.length,cr);q.check(a,q.length-b,jr)
        pts=q.at(np.linspace(0,q.length,129))[0]
        ds=np.linalg.norm(pts[:,None]-original,axis=2)
        shift=float(max(ds.min(0).max(),ds.min(1).max()))
        if shift>3.:return
        return q,parts,shift
    def verify(parts):
        trial=dict(cfg,path_lock=parts)
        validate(trial,job['ends']);Assembly(dict(job,cfg=trial))
    def result(q,parts,shift,budget):
        _,after=metrics(q.ctrl,a,b,jr,cr,q.grid)
        return dict(parts=parts,after=after,path=q.at(np.linspace(0,q.length,257))[0].tolist(),
            length=float(q.length),delta=float(q.length-base.length),shift=shift,
            jacket_ok=True,whole=True,edited=0,core_feedback=True)
    seeds=[]
    for budget in ((0.,cap) if cap>0. else (0.,)):
        if monotonic()>deadline:return
        # If a fixed-length skeleton already passed R, keep it as the seed
        # when adding room for the actual cores; don't refit the skeleton again.
        for c in (centerline(budget) if not seeds else ()):
            try:hit=check(c,budget)
            except ValueError:continue
            if not hit:continue
            q,parts,shift=hit
            try:verify(parts)
            except CoreRadiusError as exc:
                loc=getattr(exc,'location',{})
                if loc.get('side') in ('A','B') and loc.get('index') in (1,len(ref)-2):
                    seeds.append((c,loc['side']))
                break
            except ValueError:
                # Other gates are independent; try another admissible skeleton.
                if len(seeds)>=2 or monotonic()>deadline:break
                continue
            else:yield result(q,parts,shift,budget);return
        if not seeds:continue
        # When only one side failed, try just that side first, then retune both.
        # Directions at connector roots stay fixed; shared tangent at the next join stays aligned.
        for x,side in seeds:
            pairsets=[product((1.08,1.18,1.32,1.48,1.66,1.86),(1.,.85,1.14),(1.,),(1.,))
                      if side=='A' else product((1.,),(1.,),(1.15,1.35,1.6),(1.,.87,1.13)),
                      product((1.,1.08,1.18,1.32,1.48,1.66,1.86),(1.,.85,1.14),(1.,1.15,1.35,1.6),(1.,.87,1.13))]
            tested=0;seen=set()
            for option in (pairsets[:1] if budget==0. and cap>0. else pairsets):
                for ai,ao,bi,bo in option:
                    if monotonic()>deadline or tested>=112:break
                    key=(ai,ao,bi,bo)
                    if key in seen:continue
                    seen.add(key);c=x.copy()
                    c[1,1]=x[1,0]+ai*(x[1,1]-x[1,0])
                    c[1,2]=x[1,3]+ao*(x[1,2]-x[1,3]);c[2,1]=x[2,0]+ao*(x[2,1]-x[2,0])
                    c[-2,2]=x[-2,3]+bi*(x[-2,2]-x[-2,3])
                    c[-2,1]=x[-2,0]+bo*(x[-2,1]-x[-2,0]);c[-3,2]=x[-3,3]+bo*(x[-3,2]-x[-3,3])
                    if len(c)<5 and ai*ao!=1 and bi*bo!=1:continue
                    m,_=metrics(c,a,b,jr,cr,grid)
                    if m[0]>1.:continue
                    try:hit=check(c,budget)
                    except ValueError:continue
                    if not hit:continue
                    q,parts,shift=hit
                    tested+=1
                    try:verify(parts)
                    except ValueError:continue
                    yield result(q,parts,shift,budget);return
