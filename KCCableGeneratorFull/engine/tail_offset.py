"""Optional localized-route recovery for the 6P/10-pin static pilot."""
import numpy as np
from bend import Assembly
from path_first import Curve
from ports import core_limit,jacket_limit,validate
from seam50 import metrics

def fit(j, base, cap, hard, margin):
 iterations=180;fair=1.5;rootbias=1.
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
 soft=np.array([i for i in k if not any(np.linalg.norm(ref[i,3]-x)<1e-6 for x in hard)],int)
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
  reserve=3.35
  extra=1.
  padding=extra*np.maximum(np.exp(-((st-3)/8)**2),np.exp(-((L[:,None,None]-st-4)/8)**2))
  err=np.maximum(ks*(reserve+padding)-1+margin,0)
  ej=np.maximum(ks*7.60-1+margin,0)*jacket
  diff=(M@c-orig); dr=np.linalg.norm(diff,axis=-1)
  tangent=vv/speed[...,None]; cv=(dd-(dd*tangent).sum(axis=-1,keepdims=True)*tangent)/speed[...,None]**2
  jump=cv[:,:-1,-1]-cv[:,1:,0]
  xyz=M@c
  obs=[]
  for end in j['ends']:
   p=xyz-np.asarray(end['center']); U=np.asarray(end['exit']);ax=p@U
   radial=np.linalg.norm(p,axis=-1)
   back=np.clip((.2-ax)/1.0,0,1)
   obs.append((np.maximum(15.3-radial,0)*back).reshape(len(x),-1)*3.0)
  return np.column_stack([*obs,jump.reshape(len(x),-1)*fair,err.reshape(len(x),-1)*2,ej.reshape(len(x),-1)*2,
   np.maximum(L-base.length-cap+.03,0)*12, np.maximum(a+b+10-L,0)*10,
   np.maximum(dr.max((1,2))-4.7,0)*10,
   diff[:, :, ::10].reshape(len(x),-1)*.055,np.maximum(np.linalg.norm(moves,axis=-1)-4.7,0)*15,x*.06])
 q=np.zeros((1,n));q[0,-2:]=np.log(rootbias);delta=.001; damping=.05;eye=np.eye(n);stalled=0
 for i in range(iterations):
  batch=res(np.concatenate([q,q+delta*eye]));r=batch[0];jac=(batch[1:]-r).T/delta
  cost=r@r
  step=np.linalg.solve(jac.T@jac+damping*eye,-jac.T@r)
  q1=np.clip(q+np.clip(step,-.3,.3),-5,5)
  r1=res(q1)[0];cost1=r1@r1
  if cost1<cost:
   q=q1;damping=max(1.e-5,damping*.7)
   stalled=stalled+1 if cost-cost1<1.e-6 else 0
  else:damping*=3;stalled+=1
  if stalled>15: break
 c=res(q,geometry=True)[0]
 return [[label,p.tolist()] for label,p in zip(base.labels,c)]

def suggest(job, base, locked, max_extra):
    cfg=job['cfg'];a,b=cfg['a'],cfg['b']; cr,jr=core_limit(cfg),jacket_limit(cfg)
    if (cfg.get('cable_type')!='28-6P' or not cfg.get('route_r')
            or not 6<=len(base.ctrl)<=12 or (cr,jr)!=(2.35,7.60)):
        return None
    # No route is replaced here. Return only a checked option to the comparison UI.
    orig=base.at(np.linspace(0,base.length,257))[0]
    for margin in (.16,.08):
        try: parts=fit(job,base,max_extra,locked,margin)
        except (ValueError,np.linalg.LinAlgError,FloatingPointError):continue
        try:
            c=Curve(parts);delta=float(c.length-base.length)
            if delta>max_extra+1.e-7 or delta<-.10 or c.length-a-b<10:continue
            if any(np.min(np.linalg.norm(c.ctrl[:,0]-p,axis=1))>1.e-7 for p in locked):continue
            pts=c.at(np.linspace(0,c.length,257))[0]
            ds=np.linalg.norm(pts[:,None]-orig,axis=2)
            shift=float(max(ds.min(0).max(),ds.min(1).max()))
            if shift>5:continue
            c.check(0,c.length,cr); c.check(a,c.length-b,jr)
            trial=dict(cfg,path_lock=parts)
            validate(trial,job['ends']); Assembly(dict(job,cfg=trial))
        except ValueError:continue
        _,after=metrics(c.ctrl,a,b,jr,cr,c.grid)
        if after:
            return dict(before=dict(point=orig[0].tolist()),options=[
                dict(parts=parts,after=after,path=pts.tolist(),length=float(c.length),delta=delta,
                     shift=shift,jacket_ok=True,whole=True,edited=True,tail_offset=True)])
    return None
