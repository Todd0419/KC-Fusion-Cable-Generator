"""Limited-radius local tail fitting; no change to fixed endpoints."""
import math
import numpy as np
from ports import need
from path_first import Curve

def unit(v):
    n=float(np.linalg.norm(v))
    if n<1.e-9:raise ValueError('順線方向無法判定。')
    return v/n

def evaluate(controls,grid):
    d=3*np.diff(controls,axis=1)
    e=2*np.diff(d,axis=1)
    t=grid[None,:,None];u=1-t
    v=u*u*d[:,0,None]+2*u*t*d[:,1,None]+t*t*d[:,2,None]
    a=u*e[:,0,None]+t*e[:,1,None]
    speed=np.linalg.norm(v,axis=2)
    if speed.min()<1e-6:return math.inf,math.inf
    k=(a-v*(np.sum(v*a,axis=2)/speed**2)[:,:,None])/speed[:,:,None]**2
    peak=float(np.linalg.norm(k,axis=2).max())
    jump=float(np.linalg.norm(k[:-1,-1]-k[1:,0],axis=1).max())
    return peak,jump

def fit(req):
    origin=np.array(req['origin'],float)
    axes=np.array(req['axes'],float)
    original=np.array(req['parts'],float)
    count=len(original)
    need(2<=count<=3 and original.shape==(count,4,3),'只調同一端最後一或兩個接點。')
    first=bool(req['first'])
    minimum=float(req['limit'])
    cap=3.
    nodes=np.vstack([original[0,0],original[:,-1]])
    dirs=np.vstack([unit(original[0,1]-nodes[0]),*[unit(q[-1]-q[-2]) for q in original]])
    def build(nodes2,dirs2):
        frame=axes.copy();pos=origin.copy()
        res=[];data=[]
        for i in range(count):
            r,v,u=frame
            xyz=frame@(nodes2[i+1]-pos)
            fixed=2. if i==0 and first else 0.
            if xyz[2]<=(2.01 if fixed else 1.) or abs(xyz).max()>1000.:raise ValueError('超出尾端把手範圍。')
            w=dirs2[i+1]
            d=frame@w
            yaw=math.atan2(d[0],d[2]);pitch=math.asin(float(np.clip(d[1],-1,1)))
            right=unit(r*math.cos(yaw)-u*math.sin(yaw))
            start=pos+u*fixed;end=nodes2[i+1]
            h=(xyz[2]-fixed)/3
            res.append([start,start+u*h,end-w*h,end])
            data.append([*map(float,xyz),yaw,pitch])
            pos=end
            frame=np.array([right,unit(np.cross(w,right)),w])
        return np.array(res),data
    sample=np.linspace(0.,1.,129);fine=np.linspace(0.,1.,4097)
    k0,j0=evaluate(original,fine)
    need(math.isfinite(k0),'原接點有退化；請先把相鄰點拉開。')
    need(k0*minimum>1. or j0>.002,'這一處已順，沒有必要重新定點。')
    trial=[]
    def assess(n,d):
        move=np.linalg.norm(n[1:-1]-nodes[1:-1],axis=1)
        if move.max()>cap+1e-8:return
        if np.min(np.sum(d[1:-1]*dirs[1:-1],axis=1))<math.cos(math.radians(38)):return
        try:c,data=build(n,d)
        except ValueError:return
        k,j=evaluate(c,sample)
        loss=200*max(0,k*minimum-1)**2 + j*minimum + .14*k*minimum + .008*float(np.sum(move**2))
        if math.isfinite(loss):return loss,n.copy(),d.copy(),c,data,move
    guess=dirs.copy()
    for j in range(1,count):
        a=unit(nodes[j]-nodes[j-1]);b=unit(nodes[j+1]-nodes[j])
        if np.linalg.norm(a+b)>1e-6:
            new=unit(a+b)
            if new@dirs[j]>.56:guess[j]=new
    for t in (0.,.35,.7):
        v=np.array([unit((1-t)*a+t*b) for a,b in zip(dirs,guess)])
        q=assess(nodes,v)
        if q is not None:trial.append(q)
    need(trial,'已固定接點沒有可用空間。')
    best=min(trial,key=lambda q:q[0])
    for step in (1.6,.8,.4,.2):
        for _ in range(2):
            before=best
            for j in range(1,count):
                for axis in np.eye(3):
                    for sign in (-1.,1.):
                        for rotation in (False,True):
                            n=best[1].copy();d=best[2].copy()
                            if rotation:d[j]=unit(d[j]+axis*(sign*step*.13))
                            else:n[j]+=axis*(sign*step)
                            q=assess(n,d)
                            if q is not None:
                                trial.append(q)
                                if q[0]<best[0]-1e-10:best=q
            if best is before:break
    for _,_,_,c,data,move in sorted(trial,key=lambda q:q[0])[:24]:
        k,j=evaluate(c,fine)
        if k*minimum>1. or j>=j0-max(.001,.05*j0):continue
        path=Curve([[str(i),p.tolist()] for i,p in enumerate(c)])
        path.check(0,path.length,minimum)
        return dict(data=data,parts=c.tolist(),max_move=float(max(move)),jump0=j0,jump1=j)
    raise ValueError(f'在 {cap:g} mm 內找不到更順且通過 R 的接合。保留原線；請拉開紅色彎段。')


def fixed_tail(req):
    # Split only the selected cubic; never translate the selected tip.
    origin=np.asarray(req['origin'],float);axes=np.asarray(req['axes'],float)
    old=np.asarray(req['control'],float)
    fixed=2. if req['first'] else 0.
    limit=float(req['limit'])
    end=old[-1]; start=old[0]; u=axes[2]; out=unit(end-old[2])
    orig=Curve([['尾端原彎',old.tolist()]])
    length=float(orig.length)
    extra=min(5.,.2*length) if req['extend'] else 0.
    ceiling=length+extra
    sample=np.linspace(0,1,129)
    x,w=np.polynomial.legendre.leggauss(24)
    t=(1+x)/2
    def arc(c):
        _,v,_=Curve.eval(c,t)
        return float((np.linalg.norm(v,axis=1)*w).sum()/2)
    def row(frame,base,tip,turn,root):
        xyz=frame@(tip-base)
        if xyz[2]<=(2.01 if root else 1.) or np.abs(xyz).max()>1000.:raise ValueError()
        r,v,z=frame
        d=frame@turn
        yaw=math.atan2(d[0],d[2]);pitch=math.asin(float(np.clip(d[1],-1,1)))
        right=unit(r*math.cos(yaw)-z*math.sin(yaw))
        actual=unit(math.cos(pitch)*(math.cos(yaw)*z+math.sin(yaw)*r)+math.sin(pitch)*v)
        if np.linalg.norm(actual-turn)>1e-7:raise ValueError()
        h=(xyz[2]-root)/3
        q=base+z*root
        return np.array([q,q+h*z,tip-h*actual,tip]),[*xyz.tolist(),yaw,pitch],np.array([right,unit(np.cross(actual,right)),actual])
    def score(params):
        mid=params[:3]; direction=unit(params[3:])
        if np.linalg.norm(mid-seed)>cap:return None
        try:
            a,da,frame=row(axes,origin,mid,direction,fixed)
            b,db,_=row(frame,mid,end,out,0.)
        except ValueError:return None
        arcs=arc(a)+arc(b)
        if not math.isfinite(arcs):return None
        cs=np.array([a,b]);k,j=evaluate(cs,sample)
        if not math.isfinite(k+j):return None
        loss=300*max(0.,k*limit-.995)**2+30*max(0.,arcs-ceiling)**2+.09*j*limit+.05*max(0.,arcs-length)+.015*k*limit
        return loss,params.copy(),cs,[da,db],arcs
    options=[]
    cap=min(5.,max(2.,.2*length))
    for fraction in (.3,.5,.7):
        seed,v,_=Curve.eval(old,np.array([fraction]))
        seed=seed[0]; tangent=unit(v[0])
        pool=[]
        for mix in (0.,.4,.75):
            for shift in (0.,1.,-1.):
                d=unit((1-mix)*tangent+mix*unit(end-start))
                opt=score(np.r_[seed+shift*u,d])
                if opt is not None:pool.append(opt)
        if not pool:continue
        best=min(pool,key=lambda q:q[0]);options.extend(pool)
        for step in (.9,.45,.2,.09):
            for _ in range(3):
                previous=best
                for axis in range(6):
                    for sign in (-1.,1.):
                        y=best[1].copy();y[axis]+=sign*step*(.16 if axis>=3 else 1.)
                        q=score(y)
                        if q is not None:
                            options.append(q)
                            if q[0]<best[0]:best=q
                if best is previous:break
    good=[]
    for _,_,cs,data,approx in sorted(options,key=lambda q:q[0])[:40]:
        curve=Curve([[str(i),c.tolist()] for i,c in enumerate(cs)])
        if curve.length>ceiling+1.e-7:continue
        try:r=curve.check(0,curve.length,limit)
        except ValueError:continue
        peak,jump=evaluate(cs,np.linspace(0,1,4097))
        if peak*limit>1 or not math.isfinite(jump):continue
        good.append(dict(data=data,parts=cs.tolist(),radius=r,old_length=length,length=float(curve.length),jump=jump))
    need(good, ('保留原尾點，找不到在限定長度內通過 R 的路徑。請調整方向或手動加彎。'
                if req['extend'] else '保留原尾點與長度時，找不到通過 R 的順線。可另按「自動補長」。'))
    return min(good,key=lambda q:(max(0.,q['length']-length),q['jump'],q['length']) if req['extend']
               else (q['jump'],abs(q['length']-length)))
