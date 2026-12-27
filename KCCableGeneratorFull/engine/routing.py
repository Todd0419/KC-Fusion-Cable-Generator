"""Bounded route search. Coordinates and developed lengths are in assembly mm."""
import math
import numpy as np
from itertools import product
from ports import need,cut_frame

def unit(v):
    size=np.linalg.norm(v)
    need(size>1e-7,'必經點與端點重疊。')
    return v/size

N,W=np.polynomial.legendre.leggauss(12)
N=(N+1)/2
W=W/2

class Turn:
    """A straight fan-in followed by a smooth, planar bend and a straight land."""
    def __init__(self,port,length,direction,angle,straight=None):
        self.center=np.array(port['center'])
        self.axis=np.array(port['exit'])
        self.straight=length*.5 if straight is None else straight
        self.run=length-self.straight-1.25
        self.length=length
        self.angle=angle
        self.side=unit(direction-self.axis*(direction@self.axis))
        a,b,c=np.cross(self.axis,self.side)
        self.K=np.array([[0.,-c,b],[c,0.,-a],[-b,a,0.]])
        pos,tan,_=self.sample(np.array([length]))
        self.cut,self.normal=pos[0],tan[0]

    def sample(self,s):
        t=np.clip((s-self.straight)/self.run,0.,1.)
        def theta(v):return self.angle*v*v*(3-2*v)
        angle=theta(t)
        c,d=np.cos(angle),np.sin(angle)
        tangent=c[:,None]*self.axis+d[:,None]*self.side
        rot=np.eye(3)+d[:,None,None]*self.K+(1-c)[:,None,None]*(self.K@self.K)
        angles=theta(t[:,None]*N)
        x=np.minimum(s,self.straight)+self.run*t*(np.cos(angles)@W)
        y=self.run*t*(np.sin(angles)@W)
        tail=np.maximum(s-(self.length-1.25),0.)
        return self.center+x[:,None]*self.axis+y[:,None]*self.side+tail[:,None]*tangent,tangent,rot

def options(port,length,target,cfg):
    center=np.array(port['center'])
    axis=np.array(port['exit'])
    yield None,center+axis*length,axis
    if not cfg.get('shortest'):return
    direction=unit(target-center)
    # The maximum angular derivative of smoothstep is 1.5.
    cap=min(math.acos(np.clip(direction@axis,-1,1)),math.radians(80),
            (.5*length-1.25)/(1.5*cfg.get('flex',6)))
    if cap<.01 or np.linalg.norm(np.cross(direction,axis))<1e-6:return
    for angle in np.linspace(cap,.25*cap,4):
        bend=Turn(port,length,direction,angle)
        yield bend,bend.cut,bend.normal

class Cubic:
    """Clamped C2 interpolation through every waypoint using chord parameters."""
    def __init__(self,points,start,end,factor,departures=None):
        diff=np.diff(points,axis=0)
        h=np.linalg.norm(diff,axis=1)
        need(h.min()>=1. and h.sum()<=500.000001,'相鄰必經點至少相距 1 mm，外被主段上限 500 mm。')
        h/=h.sum()
        self.knots=np.r_[0.,np.cumsum(h)]
        self.knots[-1]=1.
        slopes=diff/h[:,None]
        m=np.eye(len(points))
        rhs=np.empty_like(points)
        rhs[0]=start*factor*np.linalg.norm(slopes[0])
        rhs[-1]=end*factor*np.linalg.norm(slopes[-1])
        i=np.arange(1,len(points)-1)
        m[i,i-1],m[i,i],m[i,i+1]=h[1:],2*(h[:-1]+h[1:]),h[:-1]
        rhs[1:-1]=3*(slopes[:-1]*h[1:,None]+slopes[1:]*h[:-1,None])
        if departures is not None:
            # Clamped Hermite knots have a shared incoming and outgoing derivative.
            for j,direction in enumerate(departures,1):
                m[j]=0.
                m[j,j]=1.
                rhs[j]=direction*np.linalg.norm(slopes[j])
        tangents=np.linalg.solve(m,rhs)
        u,v=tangents[:-1],tangents[1:]
        self.coeff=(points[:-1],u,(3*slopes-2*u-v)/h[:,None],(u+v-2*slopes)/h[:,None]**2)
        self.controls=np.stack([points[:-1],points[:-1]+u*h[:,None]/3,
                                points[1:]-v*h[:,None]/3,points[1:]],axis=1)

    def evaluate(self,t,order=0):
        i=np.searchsorted(self.knots[1:-1],t)
        dt=(np.asarray(t)-self.knots[i])[...,None]
        a,b,c,d=self.coeff
        if order==2:return 2*c[i]+6*dt*d[i]
        if order==1:return b[i]+dt*(2*c[i]+3*dt*d[i])
        return a[i]+dt*(b[i]+dt*(c[i]+dt*d[i]))

class Guide:
    """Local guide points and jacket cut; station ≈ developed mm."""
    def __init__(self,port,config,tag):
        self.center=np.array(port['center'])
        axis,row=np.array(port['exit']),np.array(port['row'])
        local=np.stack([row,axis,np.cross(row,axis)])
        self.axis=axis
        self.straight=config['straight']
        self.pin_straight=config['pin_straight']
        self.fan=config.get('fan')
        if self.fan:
            # Keep config.straight as the original tangent reference.
            self.straight=self.pin_straight
            self.ratios=((.48,.28),(.52,.21),(.42,.32),(.38,.38),(.30,.46),(.24,.52))[self.fan-1 if self.fan<=6 else 0]
        self.gather=config.get('gather',0.)
        self.land=1.25+self.gather
        start=self.center+self.straight*axis
        self.cut=self.center+np.array(config['cut'])@local
        via=self.center+np.array(config['via']).reshape(-1,3)@local
        self.nodes=bool(config.get('via'))
        self.fold=config.get('fold',False)
        if self.fold:
            # The cut defines a unique plane, even at exactly opposite tangents.
            l,u,s=config['cut']
            width=math.hypot(l,s)
            need(width>0.01,tag+' U 型折返需要側向寬度，請拖 L 或 S 選定回程側。')
            self.side=(l*local[0]+s*local[2])/width
            self.radius=width/2
            self.depth=self.straight
            self.straight=self.depth-self.radius
            need(self.straight>=self.pin_straight,tag+f' U 底太淺，深度至少 {self.radius+self.pin_straight:.2f} mm。')
            back=self.straight-u
            need(back>=1.5,tag+f' 剝口太靠近彎底。請把 U 減至 {self.straight-1.5:.2f} mm 以下或加深 U 底。')
            self.blended=back<self.land
            need(back+math.pi*self.radius/2>=self.land,tag+' 回程與後半弧長不足，請加深 U 底或增加側移。')
            self.normal=-axis
            self.angle=math.pi
            self.length=self.straight+math.pi*self.radius+back
            need(self.length<=100.,tag+' U 型散線中心展開長超過 100 mm，請減少底深或寬度。')
            self.breaks=np.array([self.straight,self.straight+math.pi*self.radius,self.length-self.land])
            self.orthogonal=None
            return
        if not len(via):
            need(config['cut'][1]>self.straight+1.25,
                 '剝口 U 太靠近：先提高 U，或縮短束軸直出，再留出至少 1.25 mm 的末端。')
        way=config.get('direction')
        self.orthogonal=None
        normal=unit(np.array(cut_frame(config)[2])@local)
        self.normal=normal
        if self.gather and not way:
            need(np.linalg.norm(self.cut-(via[-1] if len(via) else start))>=self.land+1.,
                 '剝口前沒有足夠的直段收束。把第一彎往前移，或沿最後出線方向拉遠剝口。')
        land=self.cut-self.land*normal
        delta=land-start
        angle=math.acos(np.clip(axis@normal,-1,1))
        if not self.fan and (way or config.get('aim')) and .05<angle<2.86 and not len(via):
            alignment=float(axis@normal)
            lift=float(delta@axis-alignment*(delta@normal))/(1-alignment**2)
            width=float(delta@normal-alignment*(delta@axis))/(1-alignment**2)
        else:
            lift=width=0.
        if (lift or width) and np.linalg.norm(delta-lift*axis-width*normal)<1e-6:
            half=math.tan(angle/2)
            offset=min(lift,width)
            radius=offset/half
            need(radius>1.,tag+'剝口前轉彎空間不足：把剝口沿箭頭方向移遠，或增加直出方向距離。')
            entry=self.straight+lift-offset
            run=angle*radius
            self.orthogonal=(entry,run,radius,width-offset)
            self.length=entry+run+width-offset+self.land
            self.angle=angle
            self.breaks=np.array([entry,entry+run,self.length-self.land])
            need(self.length<=100.,tag+'剝口中心展開長逾 100 mm。請移近剝口。')
            return
        x,y=self.ratios if self.fan else (1/3,1/3)
        departures=None
        if 'node_dirs' in config:
            departures=[]
            for j,spec in enumerate(config['node_dirs']):
                origin=config['via'][j]
                end=(config['via']+[config['cut']])[j+1]
                d=cut_frame(dict(cut=end,via=[origin],**spec))[2]
                departures.append(unit(np.array(d)@local))
        self.curve=Cubic(np.vstack([start,via,land]),axis*(3*x),normal*(3*y),1.,departures)
        v=np.unique(np.r_[np.linspace(0,1,1401),self.curve.knots])
        pts=self.curve.evaluate(v)
        self.u=v
        self.arc=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(pts,axis=0),axis=1))]
        self.length=float(self.straight+self.arc[-1]+self.land)
        self.angle=math.acos(np.clip(normal@axis,-1,1))
        speed=self.curve.evaluate(v,1)
        size=np.linalg.norm(speed,axis=1)
        need(size.min()>.001 and ((speed@axis)/size).min()>-.97,
             tag+'導引路徑反折過急。請移動導引點或剝口。')
        need(self.length<=100.,tag+'剝口中心展開長逾 100 mm。請移近剝口或導引點。')
        self.breaks=self.straight+np.interp(self.curve.knots,self.u,self.arc)

    def sample(self,s):
        if self.fold:
            a,b=self.axis,self.side
            theta=np.clip((s-self.straight)/self.radius,0.,math.pi)
            sn,cs=np.sin(theta),np.cos(theta)
            x=np.minimum(s,self.straight)+self.radius*sn-np.maximum(s-self.breaks[1],0.)
            pos=self.center+x[:,None]*a+(self.radius*(1-cs))[:,None]*b
            tangent=cs[:,None]*a+sn[:,None]*b
            rot=np.eye(3)+(cs-1)[:,None,None]*(np.outer(a,a)+np.outer(b,b))
            rot+=sn[:,None,None]*(np.outer(b,a)-np.outer(a,b))
            return pos,tangent,rot
        if self.orthogonal:
            entry,run,radius,_=self.orthogonal
            side=unit(self.normal-self.axis*(self.normal@self.axis))
            a=np.clip((s-entry)/radius,0.,self.angle)
            tangent=np.cos(a)[:,None]*self.axis+np.sin(a)[:,None]*side
            x=np.minimum(s,entry)+radius*np.sin(a)
            y=radius*(1-np.cos(a))
            pts=self.center+x[:,None]*self.axis+y[:,None]*side
            pts+=np.maximum(s-entry-run,0.)[:,None]*self.normal
            return pts,tangent,self.rotation(tangent)
        offset=np.clip(s-self.straight,0.,self.arc[-1])
        t=np.interp(offset,self.arc,self.u)
        tangent=self.curve.evaluate(t,1)
        tangent/=np.linalg.norm(tangent,axis=1)[:,None]
        pts=self.curve.evaluate(t)
        pts+=np.minimum(s-self.straight,0.)[:,None]*self.axis
        pts+=np.maximum(s-(self.length-self.land),0.)[:,None]*self.normal
        return pts,tangent,self.rotation(tangent)

    def rotation(self,tangent):
        cross=np.cross(self.axis,tangent)
        x,y,z=cross.T
        K=np.zeros((len(tangent),3,3))
        K[:,0,1],K[:,0,2],K[:,1,0],K[:,1,2],K[:,2,0],K[:,2,1]=-z,y,z,-x,-y,x
        R=np.eye(3)+K+(K@K)/(1+tangent@self.axis)[:,None,None]
        return R

def intersects(ctrl,lo,hi,depth=9):
    """Bezier convex hull rejection with a conservative cutoff at small spans."""
    if (ctrl.max(0)<lo).any() or (ctrl.min(0)>hi).any():return False
    if not depth or ((ctrl[0]>=lo)&(ctrl[0]<=hi)).all():return True
    a,b,c,d=ctrl
    x,y,z=(a+b)/2,(b+c)/2,(c+d)/2
    u,v=(x+y)/2,(y+z)/2
    w=(u+v)/2
    return intersects(np.array([a,x,u,w]),lo,hi,depth-1) or intersects(np.array([w,v,z,d]),lo,hi,depth-1)

def collision(curve,boxes):
    if not len(boxes):return None
    for j,ctrl in enumerate(curve.controls):
        overlap=((boxes[:,0]<=ctrl.max(0))&(boxes[:,1]>=ctrl.min(0))).all(axis=1)
        for lo,hi in boxes[overlap]:
            if intersects(ctrl,lo,hi):return j,lo,hi
    return None

def routes(points,start,end,boxes):
    # Prefer short paths. On a blocked span, try going around each accessible face.
    queue=[points]
    seen=set()
    for _ in range(32):
        if not queue:return
        path=queue.pop(0)
        if path.tobytes() in seen:continue
        seen.add(path.tobytes())
        try:curve=Cubic(path,start,end,1.)
        except ValueError:continue
        hit=collision(curve,boxes)
        if hit is None:
            yield path
            continue
        if len(path)>=len(points)+6:continue
        idx,lo,hi=hit
        a,b=path[idx:idx+2]
        main=int(np.argmax(np.abs(b-a)))
        t=np.clip(((hi[main]+lo[main])/2-a[main])/(b[main]-a[main]),.12,.88)
        for k in range(3):
            if k==main:continue
            for sign in (-1,1):
                for margin in (3.,12.):
                    q=a+(b-a)*t
                    q[k]=(lo[k] if sign<0 else hi[k])+sign*margin
                    if any(((q>=low)&(q<=high)).all() for low,high in boxes):continue
                    queue.append(np.insert(path,idx+1,q,axis=0))
        queue.sort(key=lambda ps:np.linalg.norm(np.diff(ps,axis=0),axis=1).sum()+4*len(ps))

def inside(points,boxes):
    return any(((points>=lo)&(points<=hi)).all(axis=-1).any() for lo,hi in boxes)

def lead_clear(port,cut,turn,boxes,space,pins,wire):
    if not len(boxes):return True
    width=max(abs(n-(port['count']+1)/2)*1.25 for n in pins)
    reach=max(width,1.4)+wire/2+space
    if turn:
        center=turn.sample(np.linspace(0,turn.length,101))[0]
        reach+=turn.length/200
        return not inside(center,boxes+np.array([-reach,reach])[:,None])
    line=np.linspace(port['center'],cut,4)
    return not any(intersects(line,lo-reach,hi+reach) for lo,hi in boxes)

def solve(route,Spine):
    cfg=route.inputs
    staged=cfg.get('staged',False)
    need(math.dist(*[p['center'] for p in route.ends])>=(1 if staged else 12),'兩端中心至少相距 12 mm。')
    route.guided=True
    via=np.array(cfg.get('via',[]),float).reshape(-1,3)
    raw=np.array(cfg.get('boxes',[]),float).reshape(-1,2,3)
    space=cfg.get('space',1.)
    boxes=raw+np.array([-1.,1.])[:,None]*(space+route.outer+.01)
    need(not inside(via,boxes),'必經點位於避障範圍內，請移動該點或檢查間隙。')
    groups=[]
    for i,key in enumerate('ab'):
        port=route.ends[i]
        target=via[0 if i==0 else -1] if len(via) else np.array(route.ends[1-i]['center'])
        manual=cfg.get('lead_turns',{}).get(key)
        guide=cfg.get('lead_guides',{}).get(key)
        if guide:
            try:turn=Guide(port,guide,key.upper()+' 端')
            except ValueError as exc:raise ValueError(f'{key.upper()} 端剝口：{exc}') from exc
            choices=[(turn,turn.cut,turn.normal)]
        elif manual:
            row,axis=np.array(port['row']),np.array(port['exit'])
            roll=math.radians(manual['azimuth'])
            direction=math.cos(roll)*row+math.sin(roll)*np.cross(row,axis)
            turn=Turn(port,cfg[key],direction,math.radians(manual['angle']),manual['straight'])
            choices=[(turn,turn.cut,turn.normal)]
        else:choices=options(port,cfg[key],target,cfg)
        group=[(turn,cut,axis) for turn,cut,axis in choices
               if not inside(cut,boxes) and lead_clear(port,cut,turn,raw,space,cfg['map_'+key],2*route.r)]
        need(group,key.upper()+' 端出線碰到已選避障外框。請改變起彎方向／位置，或確認選取範圍。')
        groups.append(group)
    radius=cfg.get('min_r',10)
    best=float('inf')
    trials=0
    candidates=[]
    for (ta,a,da),(tb,b,db) in product(*groups):
        points=np.vstack([a,via,b])
        chord=b-a
        if np.linalg.norm(chord)<(1 if staged else 10):continue
        y=unit(chord)
        if not staged and min(da@y,-db@y)<-.64:continue
        x=np.array(route.ends[0]['row'])
        if abs(x@y)>.96:x=np.cross(x,route.ends[0]['exit'])
        z=unit(np.cross(x,y))
        axes=np.column_stack([np.cross(y,z),y,z])
        for k,path in enumerate(routes(points,da,-db,boxes)):
            length=np.linalg.norm(np.diff(path,axis=0),axis=1).sum()
            candidates.append((length,path,axes,ta,tb,da,db))
            if not len(boxes) or k>=3:break
    for lower,path,axes,ta,tb,da,db in sorted(candidates,key=lambda c:c[0]):
        if lower>=best-1e-8 or trials>=160:break
        for scale in (1.,.7,1.3,.5) if cfg.get('shortest') or cfg.get('lead_turns') or cfg.get('lead_guides') else (1.,):
            if trials>=160:break
            trials+=1
            if len(boxes) and scale!=1 and collision(Cubic(path,da,-db,scale),boxes):continue
            curve=Spine((path-route.origin)@axes,da@axes,-db@axes,scale)
            # Reject excessive curvature at knots as well as on a uniform grid.
            t=np.unique(np.r_[curve.knots,np.linspace(0,1,257)])
            v=curve.evaluate(t,1)
            speed=np.linalg.norm(v,axis=1)
            if speed.min()<1e-6 or (not staged and (v[:,1]<-.65*speed).any()):continue
            if (np.linalg.norm(np.cross(v,curve.evaluate(t,2)),axis=1)*radius>speed**3).any():continue
            if np.diff(t)@((speed[:-1]+speed[1:])*.5)>best+.02:continue
            try:curve.measure()
            except ValueError:continue
            if curve.radius is not None and curve.radius<radius:continue
            if staged:
                q=curve.evaluate(t)
                dl=np.linalg.norm(np.diff(q,axis=0),axis=1)
                arc=np.r_[0.,np.cumsum(dl)]
                i,j=np.triu_indices(len(q),1)
                far=(arc[j]-arc[i])>max(10.,4*route.outer)
                if np.any(np.linalg.norm(q[j[far]]-q[i[far]],axis=1)<2*route.outer+.15):continue
            if curve.length>=best:continue
            best=curve.length
            route.spine=curve
            route.main=best
            route.axes=axes
            route.cuts=[path[0],path[-1]]
            route.turns=[ta,tb]
            route.a,route.b=[t.length if isinstance(t,Guide) else cfg[k] for t,k in zip(route.turns,'ab')]
            route.directions=axes[:,[0,2]].T
            route.detours=[p.tolist() for p in path[1:-1] if not (via==p).all(1).any()]
    if staged:
        need(math.isfinite(best),'兩端出線保留：中段無法順接。請移動必經點或核對外被最小彎曲半徑。')
    need(math.isfinite(best),'搜尋不到可行路徑。請拉開必經點、調整分線長度、間隙或半徑限制。')
    route.tested=trials
