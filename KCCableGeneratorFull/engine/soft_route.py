"""Bounded refit of soft mid-route points; wire/STEP gates live outside the search."""
from itertools import product
from time import monotonic
import numpy as np
from bend import Assembly
from path_first import Curve
from ports import validate
from seam50 import metrics

def fit(j, base, jr, cr, margin, cap, hard):
 # Reserve room for the core offsets during search; model validation keeps the original limits.
 iterations=180; fair=1.5
 cfg=j['cfg'];a,b=cfg['a'],cfg['b'];ref=base.ctrl
 t=np.linspace(0,1,81);u=1-t
 M=np.array([u**3,3*t*u*u,3*t*t*u,t**3]).T
 D=3*np.array([-u*u,u*u-2*t*u,2*t*u-t*t,t*t]).T
 DD=6*np.array([u,-2+3*t,1-3*t,t]).T
 unit=lambda x:x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1e-10)
 m=len(ref); k=np.arange(1,m-2)
 av=ref[k,3]-ref[k,2];bv=ref[k+1,1]-ref[k+1,0]; axis=unit(unit(av)+unit(bv))
 v=unit(np.cross(axis,np.eye(3)[np.argmin(np.abs(axis),axis=1)])); w=np.cross(axis,v)
 LA=np.linalg.norm(av,axis=1);LB=np.linalg.norm(bv,axis=1)
 orig=M@ref; split=len(k)*4; labs=base.labels
 soft=np.array([i for i in k if labs[i].startswith('中段') and labs[i+1].startswith('中段') and not any(np.linalg.norm(ref[i,3]-x)<1e-6 for x in hard)],int)
 n=split+3*len(soft)+2
 def res(x,geometry=False):
  a2=x[...,:split].reshape(-1,len(k),4);last=x[...,-2:]
  moves=x[...,split:-2].reshape(len(x),len(soft),3)
  c=np.repeat(ref[None],len(x),axis=0)
  v2=unit(axis+v*a2[:,:,0,None]+w*a2[:,:,1,None])
  c[:,k,2]=ref[k,3]-v2*(LA*np.exp(a2[:,:,2]))[:,:,None]
  c[:,k+1,1]=ref[k+1,0]+v2*(LB*np.exp(a2[:,:,3]))[:,:,None]
  for z,i,h,e in [(0,1,1,0),(1,-2,2,3)]:
   c[:,i,h]=ref[i,e]+(ref[i,h]-ref[i,e])*np.exp(last[:,z,None])
  if len(soft):
   c[:,soft,2:]+=moves[:,:,None,:];c[:,soft+1,:2]+=moves[:,:,None,:]
  if geometry:return c
  vv=D@c;dd=DD@c;speed=np.maximum(np.linalg.norm(vv,axis=-1),1.e-8)
  ks=np.linalg.norm(np.cross(vv,dd),axis=-1)/speed**3
  ar=np.cumsum((speed[...,1:]+speed[...,:-1])/(2*(len(t)-1)),axis=-1)
  ar=np.concatenate((np.zeros_like(ar[...,:1]),ar),axis=-1)
  ends=np.cumsum(ar[...,-1],axis=-1); L=ends[...,-1];st=ar+np.concatenate((np.zeros_like(ends[...,:1]),ends[...,:-1]),axis=-1)[...,None]
  # A narrow transition ramp guides the optimizer; never changes final exact strip checks.
  jacket=np.clip(np.minimum(st-a,L[:,None,None]-b-st)/.7+1,0,1)
  reserve=cr+.90
  extra=1.
  padding=extra*np.maximum(np.exp(-((st-2)/4)**2),np.exp(-((L[:,None,None]-st-8.8)/4)**2))
  err=np.maximum(ks*(reserve+padding)-1+margin,0)
  ej=np.maximum(ks*jr-1+margin,0)*jacket
  diff=(M@c-orig); dr=np.linalg.norm(diff,axis=-1)
  tangent=vv/speed[...,None]; cv=(dd-(dd*tangent).sum(axis=-1,keepdims=True)*tangent)/speed[...,None]**2
  jump=cv[:,:-1,-1]-cv[:,1:,0]
  return np.column_stack([jump.reshape(len(x),-1)*fair,err.reshape(len(x),-1)*2,ej.reshape(len(x),-1)*2,
   np.maximum(L-base.length-cap+.03,0)*12, np.maximum(a+b+10-L,0)*10,
   np.maximum(dr.max((1,2))-2.7,0)*10,
   diff[:, :, ::10].reshape(len(x),-1)*.055,np.maximum(np.linalg.norm(moves,axis=-1)-2,0)*15,x*.06])
 q=np.zeros((1,n));delta=.001; damping=.05;eye=np.eye(n);stalled=0
 for i in range(iterations):
  batch=res(np.concatenate([q,q+delta*eye]));r=batch[0];jac=(batch[1:]-r).T/delta
  cost=r@r
  step=np.linalg.solve(jac.T@jac+damping*eye,-jac.T@r)
  q1=np.clip(q+np.clip(step,-.3,.3),-2,2)
  r1=res(q1)[0];cost1=r1@r1
  if cost1<cost:
   q=q1;damping=max(1.e-5,damping*.7)
   stalled=stalled+1 if cost-cost1<1.e-6 else 0
  else:damping*=3;stalled+=1
  if stalled>15: break
 c=res(q,geometry=True)[0]
 return [[label,p.tolist()] for label,p in zip(base.labels,c)]

def suggestion(job, base, anchors, max_extra, jr, cr):
    # Narrow pilot scope; retain the existing solver on other cable profiles.
    if job['cfg'].get('cable_type')!='28-3P' or not 5<=len(base.ctrl)<=20:
        return None
    original=base.at(np.linspace(0,base.length,257))[0]
    cfg=job['cfg'];a,b=cfg['a'],cfg['b'];deadline=monotonic()+7.
    if not any(l.startswith('中段') and r.startswith('中段') and
               all(np.linalg.norm(q-x)>1.e-6 for x in anchors)
               for q,l,r in zip(base.ctrl[:-1,3],base.labels,base.labels[1:])):
        return None
    def assess(parts,budget):
        try:
            q=Curve(parts)
            delta=float(q.length-base.length)
            if q.length-a-b<10 or delta>budget+1.e-7 or delta<-.10: return None,''
            q.check(0,q.length,cr);q.check(a,q.length-b,jr)
            pts=q.at(np.linspace(0,q.length,257))[0]
            ds=np.linalg.norm(pts[:,None]-original,axis=2)
            shift=float(max(ds.min(0).max(),ds.min(1).max()))
            moves=float(np.linalg.norm(q.ctrl[:,0]-base.ctrl[:,0],axis=1).max())
            if shift>3 or moves>2.001:return None,''
            if any(np.min(np.linalg.norm(q.ctrl[:,0]-x,axis=1))>1.e-7 for x in anchors):return None,''
        except ValueError:return None,''
        trial=dict(cfg,path_lock=parts)
        try:validate(trial,job['ends']);Assembly(dict(job,cfg=trial))
        except ValueError as exc:return None,str(exc)
        _,after=metrics(q.ctrl,a,b,jr,cr,q.grid)
        if after is None:return None,''
        return dict(parts=parts,after=after,path=pts.tolist(),length=float(q.length),
                    delta=delta,shift=shift,jacket_ok=True,whole=True,edited=True,soft_route=True),''
    for budget in ((0.,max_extra) if max_extra>0 else (0.,)):
        for margin in (.16,.08,.22):
            if monotonic()>deadline:return None
            try:parts=fit(job,base,jr,cr,margin,budget,anchors)
            except (ValueError,np.linalg.LinAlgError,FloatingPointError):continue
            answer,why=assess(parts,budget)
            if answer:return answer
            if not why.startswith(('A 端散線','B 端散線')):continue
            side=why[0]; k,h,e=(1,1,0) if side=='A' else (-2,2,3)
            shared=((k,2,3),(k+1,1,0)) if side=='A' else ((k,1,0),(k-1,2,3))
            x=np.array([p for _,p in parts])
            for scale,joint in product((1.08,1.2,1.4,1.65,1.9,.90),(1.,1.15,.88)):
                if monotonic()>deadline:return None
                v=x.copy();v[k,h]=x[k,e]+scale*(x[k,h]-x[k,e])
                for z,hi,en in shared:v[z,hi]=x[z,en]+joint*(x[z,hi]-x[z,en])
                p=[[label,c.tolist()] for label,c in zip(base.labels,v)]
                answer,_=assess(p,budget)
                if answer:return answer
    return None
