"""3-D pose of a cable. Station s measures developed length between jacket cuts."""
import math
import numpy as np
import ports
from ports import board_port,guided,jacket_limit,core_colors
CORE_KEYS=ports.CORES
from fixed_length import choose
E=np.eye(3)
# Shared immutable stations for all requests in one preview process.
GRID=np.linspace(0.,1.,513)
CURVATURE_GRID=np.linspace(0.,1.,8193)
NODES,WEIGHTS=np.polynomial.legendre.leggauss(6)
for values in (GRID,CURVATURE_GRID,NODES,WEIGHTS):values.setflags(write=False)

def normalized(v):
    return v/np.linalg.norm(v,axis=-1,keepdims=True)

def aligned(tangents):
    # Minimum rotation which carries global +Y onto the local tangent.
    v=(tangents+E[1])/(1+tangents[:,1:2])
    return E[0]-v*tangents[:,0:1],E[2]-v*tangents[:,2:3]

class Spine:
    def __init__(self,first,last,rot0,rot,fixed_mm,bow_deg,board=False,offset=None,local=None):
        self.rot=rot
        self.first,self.last=first,last
        d=last-first
        h=np.linalg.norm(d)
        v,w=h*rot0[:,1],h*rot[:,1]
        self.coeff=np.array([self.first,v,np.zeros(3),10*d-6*v-4*w,-15*d+8*v+7*w,6*d-3*v-3*w])
        self.profile='free' if fixed_mm is None else 'fixed'
        # Parallel board connectors: approximate a semicircle between strip planes
        # instead of concentrating curvature at both shoulders. Keep exact endpoint
        # tangents and blend the small axial height difference over the full turn.
        direction=rot0[:,1]
        axial=float(d@direction)
        chord=d-axial*direction
        span=np.linalg.norm(chord)
        if (board and fixed_mm is None and np.linalg.norm(direction+rot[:,1])<1.e-8
                and 20-1.e-7 <= span <= 310+1.e-7 and abs(axial)<=.15*span+1.e-7):
            self.profile='parallel-U'
            v=math.pi*span/2*direction
            a=math.pi**2/4*chord
            self.coeff=np.array([first,v,a,10*d-2*v-4*a,-15*d+v+5*a,6*d-2*a])
        self.fixed=None
        if fixed_mm is not None:
            self.coeff,self.fixed=choose(self.coeff,d,fixed_mm,bow_deg)
        elif offset is not None and np.any(offset):
            # 64 t³ (1-t)³ is 1 at t=.5 and zero through second order at
            # both ends. Moving the handle never changes the strip tangents.
            self.coeff=np.pad(self.coeff,((0,1),(0,0)))
            self.coeff[3:]+=np.array([64.,-192.,192.,-64.])[:,None]*offset
        self.dc=np.polynomial.polynomial.polyder(self.coeff)
        self.ddc=np.polynomial.polynomial.polyder(self.dc)
        # Each half of the parameter domain has a compact C2 correction.
        # Legacy midpoint settings still define the entire underlying path.
        self.local=None
        if local is not None and np.any(local):
            if fixed_mm is not None:raise ValueError('固定總長不支援局部偏移。')
            self.local=np.asarray(local,dtype=float)
        self.measure(fixed_mm)

    def measure(self,fixed_mm=None):
        self.grid=GRID
        self.nodes,self.weights=NODES,WEIGHTS
        # Every 16th curvature sample is also an arc grid station.
        u=CURVATURE_GRID
        vel=self.evaluate(u,1)
        speed=np.linalg.norm(vel,axis=1)
        if speed.min()<1.e-6 or (vel[:,1]<-.65*speed).any():
            raise ValueError('主段局部折返或停滯，請減少偏移。')
        acc=self.evaluate(u,2)
        k=np.linalg.norm(np.cross(vel,acc),axis=1)/speed**3
        peak=int(np.argmax(k))
        self.radius=None if k[peak]<1.e-10 else float(1/k[peak])
        self.zone=None if self.radius is None else ('前段' if u[peak]<.4 else '後段' if u[peak]>.6 else '中段')
        if self.radius is not None and self.radius<10.:
            hint='請改變彎向角或姿態' if fixed_mm is not None else '請減少該段偏移或改變姿態'
            raise ValueError(f'{self.zone}半徑僅 {self.radius:.2f} mm，低於幾何下限 10 mm。{hint}。')
        self.s=np.r_[0.,np.cumsum(self.integral(self.grid[:-1],self.grid[1:]))]
        self.length=float(self.s[-1])
        if fixed_mm is not None and abs(self.length-fixed_mm)>1.e-6:
            raise ValueError('定長曲線積分未收斂，請調整姿態')
        if self.length>500.000001:
            raise ValueError('主段弧長超出本版 500 mm 上限')
        if fixed_mm is not None:
            self.s*=fixed_mm/self.length
            self.length=fixed_mm

    @staticmethod
    def poly(c,t):
        return np.polynomial.polynomial.polyval(t,c).T

    def evaluate(self,t,order=0):
        """Position or first/second derivative with respect to global t."""
        value=self.poly((self.coeff,self.dc,self.ddc)[order],t)
        if self.local is None:return value
        t=np.asarray(t)
        half=(t>=.5).astype(int)
        u=np.clip(2*t-half,0.,1.)
        b=u*(1-u)
        if order==0:weight=64*b**3
        elif order==1:weight=384*b*b*(1-2*u)
        else:weight=1536*b*(1-5*b)
        return value+weight[...,None]*self.local[half]

    def integral(self,a,b):
        dt=(b-a)/2
        ts=(b+a)[:,None]/2+dt[:,None]*self.nodes
        speeds=np.linalg.norm(self.evaluate(ts.ravel(),1),axis=1).reshape(ts.shape)
        return dt*(speeds@self.weights)

    def frame(self,s):
        s=np.atleast_1d(s).astype(float)
        u=np.clip(s,0,self.length)
        i=np.clip(np.searchsorted(self.s,u,'right')-1,0,len(self.grid)-2)
        t=np.interp(u,self.s,self.grid)
        # Newton correction of the inverse arc length map within each grid interval.
        for _ in range(2):
            error=self.s[i]+self.integral(self.grid[i],t)-u
            t-=error/np.linalg.norm(self.evaluate(t,1),axis=1)
        tangent=normalized(self.evaluate(t,1))
        center=self.evaluate(t)+(s-u)[:,None]*tangent
        x,z=aligned(tangent)
        return center,np.stack([x,tangent,z],axis=2)

def hermite(knots,sections,one_sided=False):
    # Exact end stations. C1 cubic representation of the exposed surface.
    h=.0001
    p=sections(knots)
    d=(sections(knots+h)-sections(knots-h))/(2*h)
    if one_sided:
        # The tangent extension beyond a cap is straight. Sample within the
        # actual curve at both ends so the Hermite handles see its curvature.
        for i,step in ((0,h),(-1,-h)):
            q,r=sections(knots[i]+np.array([step,2*step]))
            d[i]=(-3*p[i]+4*q-r)/(2*step)
    step=np.diff(knots)[:,None,None]/3
    handles=np.stack([p[:-1]+d[:-1]*step,p[1:]-d[1:]*step],axis=1)
    return knots,np.concatenate([p[:1],handles.reshape(-1,3,3),p[-1:]])

def circular_segment(start,tangent,end):
    """One arc from a point and tangent to the join. Stable straight limit."""
    chord=end-start
    size=np.linalg.norm(chord)
    forward=float(tangent@chord)
    if size<1e-5 or forward<=0:raise ValueError('圓弧回折，請增加剝口空間。')
    side=chord-forward*tangent
    lateral=np.linalg.norm(side)
    side=side/max(lateral,1e-14)
    angle=2*math.atan2(lateral,forward)
    arc=size/np.sinc(angle/(2*math.pi))
    def sample(s):
        theta=s*angle/arc
        # Start with the tangent and integrate it exactly.
        x=s*np.sinc(theta/math.pi)
        y=s*np.sin(theta/2)*np.sinc(theta/(2*math.pi))
        return (start+x[:,None]*tangent+y[:,None]*side,
                np.cos(theta)[:,None]*tangent+np.sin(theta)[:,None]*side)
    return arc,sample

def paired_arcs(start,axis,target,turn,length,radius,row,across,land):
    # Weighted biarc. The two circles share a point and a tangent. Their
    # planes may differ because each pin has its own 3D jacket slot.
    pin=turn.pin_straight
    p0=start+pin*axis
    p1=target-land*turn.normal
    chord=p1-p0
    ratio=(1.,.65,1.5,.4,2.5,.4,.4,.55,.55)[turn.fan-11]
    a=2*ratio*max(0.,1-axis@turn.normal)
    b=2*(chord@(axis+ratio*turn.normal))
    c=chord@chord
    if b<=1e-7:raise ValueError('雙弧收束方向不符。')
    d=2*c/(b+math.sqrt(b*b+4*a*c))
    join=(ratio*(p0+d*axis)+(p1-ratio*d*turn.normal))/(1+ratio)
    left,first=circular_segment(p0,axis,join)
    right,last=circular_segment(p1,-turn.normal,join)
    if np.linalg.norm(first(np.array([left]))[1]+last(np.array([right]))[1])>1e-7:
        raise ValueError('雙弧接線不連續。')
    scale=(pin+left+right+land)/length
    lift=np.zeros(3)
    if turn.fan>=16:
        normal=np.cross(axis,turn.normal)
        if np.linalg.norm(normal)<.1:raise ValueError('錯層雙弧需要明確的轉彎平面。')
        normal=normal/np.linalg.norm(normal)
        side=normal@((target-turn.cut))
        lift=normal*(1 if side>0 else -1)*(.16 if turn.fan in (16,18) else .32)
    def sections(stations):
        s=stations*scale-pin
        x,v=first(np.clip(s,0.,left))
        y,w=last(np.clip(left+right-s,0.,right))
        center=np.where((s<=left)[:,None],x,y)
        tangent=np.where((s<=left)[:,None],v,-w)
        if turn.fan>=16:
            u=np.clip(s/(left+right),0.,1.)[:,None]
            center+=16*u**2*(1-u)**2*lift
            tangent=normalized(tangent+32*u*(1-u)*(1-2*u)/(left+right)*lift)
        if (tangent@axis<-.95).any():raise ValueError('雙弧過度反折。')
        center+=np.minimum(s,0.)[:,None]*axis+np.maximum(s-left-right,0.)[:,None]*turn.normal
        rot=turn.rotation(tangent)
        return np.stack([center,radius*(rot@row),radius*(rot@across)],axis=1)
    sections.joins=np.array([pin,pin+left,pin+left+right])/scale
    return sections

def lead_sections(port,pin,slot,length,radius=.35,turn=None):
    # Assign slots in physical PIN order so crossings never need internal routing.
    row,axis=np.array(port['row']),np.array(port['exit'])
    across=np.cross(row,axis)
    start=np.array(ports.pin(port,pin))
    # Modelled slot spacing, not a vendor specification.
    pitch,height=(.54,.62) if radius>.375 else (.48,.47)
    lateral=(slot-2.5)*pitch
    depth=height if slot%2 else -height
    end=np.array(port['center'])+row*lateral+across*depth
    offset=end-start
    land=1.25
    straight=turn.straight if turn else length
    pin_land=getattr(turn,'pin_straight',land)
    if getattr(turn,'fan',None):
        # Each pin goes to its assigned jacket slot with the same end tangents.
        # Parameterize by arc length so the straight lands remain exact.
        x,y=turn.ratios
        target=turn.cut+turn.rotation(turn.normal[None,:])[0]@(end-turn.center)
        if turn.fan>=11:
            return paired_arcs(start,axis,target,turn,length,radius,row,across,land)
        curve=Cubic(np.stack([start+pin_land*axis,target-land*turn.normal]),
                    axis*(3*x),turn.normal*(3*y),1.)
        grid=np.linspace(0.,1.,1025)
        # A compact offset with zero displacement and slope at both ends.
        lift=np.zeros(3)
        if turn.fan>6:
            roll=(0.,0.,.12,-.12)[turn.fan-7]
            mid=normalized((axis+turn.normal)[None,:])
            half=turn.rotation(mid)[0]
            spread=(.08 if turn.fan==7 else .16)*(1 if slot%2 else -1)
            lift=half@((lateral*(math.cos(roll)-1)-depth*math.sin(roll))*row+
                       (depth*(math.cos(roll)-1)+lateral*math.sin(roll)+spread)*across)
        def path(t):
            return curve.evaluate(t)+(16*t*t*(1-t)**2)[:,None]*lift
        points=path(grid)
        arc=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
        scale=(pin_land+arc[-1]+land)/length
        def fan_sections(stations):
            stations=stations*scale
            t=np.interp(stations-pin_land,arc,grid)
            tangent=normalized(curve.evaluate(t,1)+(32*t*(1-t)*(1-2*t))[:,None]*lift)
            center=path(t)
            center+=np.minimum(stations-pin_land,0.)[:,None]*axis
            center+=np.maximum(stations-pin_land-arc[-1],0.)[:,None]*turn.normal
            rot=turn.rotation(tangent)
            return np.stack([center,radius*(rot@row),radius*(rot@across)],axis=1)
        fan_sections.bounds=(pin_land/scale,length-land/scale)
        return fan_sections
    run=straight-pin_land-land
    if getattr(turn,'gather',0.):
        fold=getattr(turn,'fold',False)
        if fold:
            # Rescale by the actual pin arc length, so derivative magnitude
            # stays continuous at the two circle/straight joins.
            entry,exit_arc,_=turn.breaks
            radial=turn.radius-(start-turn.center)@turn.side
            if radial<=radius:raise ValueError(f'U 型折返太窄，第 {pin} 孔位於轉心內。請拉開 L 或 S。')
            extra=math.pi*(radial-turn.radius)
            scale=(length+extra)/length
            if turn.blended:
                # Parameterize the gather by distance along each offset arc.
                # This keeps its transverse derivative continuous at the
                # circle-to-line join, where the centreline curvature jumps.
                overlap=turn.land-(length-exit_arc)
                y=np.linspace(0.,overlap,2049)
                t0=y/turn.gather
                rho=radial-(offset@turn.side)*t0**3*(10+t0*(-15+6*t0))
                if rho.min()<=radius:raise ValueError('U 型折返內圈太窄，請增加側移。')
                phase=np.r_[0.,np.cumsum(np.diff(y)*(.5/rho[1:]+.5/rho[:-1]))]
                if phase[-1]>math.pi/2:raise ValueError('回程不足，請加深 U 底以保留前半弧孔距。')
                begin=entry+(math.pi-phase[-1])*radial
                extra=begin+overlap-exit_arc
                scale=(length+extra)/length
                arc=begin+y
                grid=entry+turn.radius*(math.pi-phase[-1]+phase)
        def flat_sections(stations):
            if fold:
                actual=stations*scale
                if turn.blended:
                    stations=np.interp(actual,arc,grid)+np.maximum(actual-arc[-1],0.)
                    stations=np.where(actual<begin,np.minimum(actual,entry)+np.maximum(actual-entry,0.)*turn.radius/radial,stations)
                else:stations=actual-np.clip((actual-entry)/(math.pi*radial),0.,1.)*extra
            path,tangent,rot=turn.sample(stations)
            t=np.clip((stations-(length-turn.land))/turn.gather,0.,1.)[:,None]
            if fold and turn.blended:t=np.clip((actual-begin)/turn.gather,0.,1.)[:,None]
            v=rot@row
            w=rot@across
            path+=rot@(start-port['center'])+(rot@offset)*(t**3*(10+t*(-15+6*t)))
            slant=normalized(tangent+(30*t*t*(1-t)**2/turn.gather)*(rot@offset))
            blend=(slant+tangent)/(1+(slant*tangent).sum(axis=1))[:,None]
            x=v-blend*(slant*v).sum(axis=1)[:,None]
            z=w-blend*(slant*w).sum(axis=1)[:,None]
            return np.stack([path,radius*x,radius*z],axis=1)
        if fold:
            gather_at=begin/scale if turn.blended else length-turn.land/scale
            flat_sections.limits=(entry/scale,(exit_arc+extra)/scale,gather_at,length-land/scale)
        return flat_sections
    def sections(stations):
        t=np.clip((stations-pin_land)/run,0.,1.)[:,None]
        center=start+stations[:,None]*axis+(t**3*(10+t*(-15+6*t)))*offset
        tangent=normalized(axis+30*t*t*(1-t)**2/run*offset)
        v=(tangent+axis)/(1+tangent@axis)[:,None]
        x=row-v*(tangent@row)[:,None]
        z=across-v*(tangent@across)[:,None]
        if turn:
            mask=stations>straight
            if mask.any():
                path,axis_t,rot=turn.sample(stations[mask])
                center[mask]=path+rot@(end-port['center'])
                x[mask],z[mask]=rot@row,rot@across
        return np.stack([center,radius*x,radius*z],axis=1)
    if getattr(turn,'joints',np.empty(0)).size:
        # Reparameterize each offset core by its own developed distance.
        # This removes jumps in offset speed at straight/fillet transitions.
        s=np.unique(np.r_[np.linspace(straight,length,8193),turn.joints])
        center=sections(s)[:,0]
        arc=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(center,axis=0),axis=1))]
        arc=straight+arc*((length-straight)/arc[-1])
        def resampled(x):
            return sections(np.where(x<=straight,x,np.interp(x,arc,s)))
        resampled.corners=np.interp(turn.joints,s,arc)
        return resampled
    return sections

def lead(port,pin,slot,length,radius=.35,turn=None):
    sections=lead_sections(port,pin,slot,length,radius,turn)
    land=1.25
    straight=turn.straight if turn else length
    # Blend tangents continuously into the straight lands, including the tube frame.
    # Fewer spans for nearly straight leads. Check surface deviation including
    # the frame, so the outside profile stays within the sampled tolerance.
    for n in ((3,4,6,8,10,16,24,40,64) if hasattr(turn,'breaks') else (3,4,6,8,10,16,24)):
        knots=np.r_[0.,np.linspace(getattr(turn,'pin_straight',land),straight-land,n+1),straight]
        if turn:knots=np.r_[knots,np.linspace(straight,length-land,n+1)[1:],length]
        if hasattr(turn,'breaks'):knots=np.unique(np.round(np.r_[knots,turn.breaks],9))
        if getattr(turn,'gather',0.):
            knots=np.unique(np.round(np.r_[0.,np.linspace(0,length,n+1),turn.breaks,
                np.linspace(length-turn.land,length-land,n+1),length],9))
        if getattr(turn,'fold',False):
            a,b,c,d=sections.limits
            knots=np.unique(np.r_[0.,a-.15,np.linspace(a,b,max(n,12)+1),
                b+min(.15,(d-b)/2),np.linspace(c,d,n+1),length])
            knots=knots[np.r_[True,np.diff(knots)>1e-6]]
        if hasattr(sections,'joins'):
            a,b,c=sections.joins
            h=min(.12,(b-a)/4,(c-b)/4,a/3,(length-c)/3)
            knots=np.r_[0.,a-h,a,np.linspace(a+h,b-h,n),b,np.linspace(b+h,c-h,n),c,c+h,length]
        elif getattr(turn,'fan',None):
            a,b=sections.bounds
            knots=np.r_[0.,a-.12,np.linspace(a,b,n+1),b+.12,length]
        if hasattr(sections,'corners'):
            joins=(sections.corners[:,None]+np.array([-.04,0.,.04])).ravel()
            knots=np.unique(np.r_[knots,joins[(joins>straight)&(joins<length)]])
        k,c=hermite(knots,sections,turn is not None)
        from spline_spans import spans_from_controls
        if surface_error(sections,k,spans_from_controls(k,c))<.01:
            return k,c
    raise ValueError('分線外形超出輕量模型精度')

def tail_details(port,pin_map,length,radius,turn,cut):
    """Sample developed length and radius at actual individual core centerlines."""
    values=[]
    for pin in pin_map:
        fn=lead_sections(port,pin,sorted(pin_map).index(pin),length,radius,turn)
        q=fn(np.linspace(0,length,385))[:,0]
        ds=np.linalg.norm(np.diff(q,axis=0),axis=1)
        u,v=np.diff(q,axis=0)[:-1],np.diff(q,axis=0)[1:]
        twice=np.linalg.norm(np.cross(u,v),axis=1)
        rad=np.divide(np.linalg.norm(u,axis=1)*np.linalg.norm(v,axis=1)*np.linalg.norm(u+v,axis=1),
            2*twice,out=np.full_like(twice,np.inf),where=twice>1e-11)
        r=float(rad.min())
        values.append(dict(pin=pin,length=float(ds.sum()),radius=r if math.isfinite(r) else None,
                           path=q[::8].tolist(),radius_point=q[1+int(rad.argmin())].tolist() if math.isfinite(r) else None))
    return dict(length=length,cut=cut.tolist(),cores=values)


def surface_error(fn,k,spans):
    t=np.arange(1,16)/16
    basis=np.stack([(1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3],axis=1)
    ref=fn((k[:-1,None]+np.diff(k)[:,None]*t).ravel())
    trial=np.einsum('tk,nkij->ntij',basis,spans).reshape(-1,3,3)
    return np.max(np.linalg.norm(ref-trial,axis=2).sum(1))

def bend_directions(port,y,anchor=None):
    """Transport the saved bend frame by the shortest rotation of the chord in A."""
    x,a=np.asarray(port['row']),np.asarray(port['exit'])
    z=np.cross(x,a)
    start=y if anchor is None else normalized(np.column_stack([x,a,z])@np.asarray(anchor))
    seed=a if abs(a@start)<.94 else z
    up=normalized(seed-start*(seed@start))
    if anchor is not None:
        # At a half turn there is no unique shortest rotation. Preserve up.
        cosine=float(start@y)
        if cosine>-1+1e-8:
            up=up-(up@y)/(1+cosine)*(start+y)
        up=normalized(up-y*(up@y))
    return np.array([up,np.cross(y,up)])

from routing import Cubic,solve

class GuidedSpine(Cubic,Spine):
    profile='guided'
    fixed=None

class Route:
    """Shared preview/build centerline. No CAD or surface generation."""
    def __init__(self,request):
        cfg=request['cfg']
        a,b=cfg['a'],cfg['b']
        ports=request['ends']
        self.origin=np.asarray(ports[0]['center'])
        delta=np.asarray(ports[1]['center'])-self.origin
        A,B=[np.asarray(e['exit']) for e in ports]
        first,last=a*A,delta+b*B
        self.turns=[None,None]
        self.guided=False
        self.ends=ports
        self.inputs=cfg
        self.r=cfg.get('wire',.7)/2
        self.outer=cfg.get('od',4.1)/2
        self.a,self.b=a,b
        self.shift=np.array(cfg.get('shift',[0.,0.]))
        self.shoulders=np.asarray(cfg.get('shoulders',[[0.,0.],[0.,0.]]),dtype=float)
        if cfg.get('path_lock'):
            from path_first import apply
            apply(self,cfg)
            return
        if guided(cfg):
            solve(self,GuidedSpine)
            return
        h=np.linalg.norm(last-first)
        if h<10 or h>500.000001 or np.linalg.norm(delta)<12:
            raise ValueError('剝口距離須在 10 至 500 mm，且兩端中心至少相距 12 mm。請調整姿態或剝線長度。')
        y=(last-first)/h
        x=np.array(ports[0]['row'])
        if abs(x@y)>.96:x=np.cross(x,A)
        z=normalized(np.cross(x,y))
        self.axes=np.column_stack([np.cross(y,z),y,z])
        def rotation(port,normal):
            x=np.asarray(port['row'])
            return self.axes.T@np.column_stack([x,normal,np.cross(x,normal)])
        ra,rb=rotation(ports[0],A),rotation(ports[1],-B)
        if min(ra[1,1],rb[1,1])<-.64:
            raise ValueError('接頭朝向背離可用路徑，請改變姿態或調整剝線長度。')
        # A local frame, so rolling the whole assembly also rotates the handles.
        self.directions=bend_directions(ports[0],y,request.get('bend_anchor'))
        local=self.shoulders@self.directions@self.axes
        offset=self.shift@self.directions
        self.spine=Spine(self.axes.T@first,self.axes.T@last,ra,rb,cfg['total']-a-b if cfg['total'] else None,cfg['bow'],
                         board=all(board_port(e) for e in ports),offset=self.axes.T@offset,local=local)
        self.main=self.spine.length
        if self.spine.radius is not None and self.spine.radius<cfg.get('min_r',10):
            raise ValueError('外被半徑低於設定下限。')
        self.cuts=[self.origin+first,self.origin+last]

    def guide_details(self):
        if hasattr(self,'pair_details'):return self.pair_details
        return [tail_details(port,self.inputs['map_'+key],length,self.r,turn,cut)
                for port,key,length,turn,cut in zip(self.ends,'ab',(self.a,self.b),self.turns,self.cuts)]

    def preview(self):
        # Preserve the exact parameter midpoint, including asymmetric poses.
        pts=self.spine.evaluate(GRID[::4])@self.axes.T+self.origin
        controls=pts[[32,96],None,:]-self.shoulders[:,:,None]*self.directions[None,:,:]
        extra={}
        if self.guided:
            leads=[]
            for i,turn in enumerate(self.turns):
                leads.append((turn.sample(np.linspace(0,turn.length,25))[0] if turn else
                              np.array([self.ends[i]['center'],self.cuts[i]])).tolist())
            extra=dict(leads=leads,angles=[round(math.degrees(t.angle),2) if t else 0 for t in self.turns],
                       detours=self.detours,via=self.inputs.get('via',[]),tested=self.tested)
        if self.inputs.get('lead_guides') or self.inputs.get('path_lock'):extra['guide_details']=self.guide_details()
        if hasattr(self,'bundle_note'):extra['bundle_note']=self.bundle_note
        return dict(path=pts.tolist(),directions=self.directions.tolist(),**extra,
                    shoulder_origins=controls.tolist(),
                    origins=(pts[64]-self.shift[:,None]*self.directions).tolist(),
                    total=self.main+self.a+self.b,radius=self.spine.radius,zone=self.spine.zone,profile=self.spine.profile)

class CoreRadiusError(ValueError):
    """A fitted core did not pass the curvature bound."""


def check_fan_spans(geometry,minimum,label):
    # Bound curvature over each exported cubic, including between samples.
    # The velocity is a quadratic Bezier. Its projection on the chord
    # bounds speed below; acceleration is linear and bounded by its ends.
    from spline_spans import spans_from_controls
    spans=spans_from_controls(*geometry)[:,:,0]
    for depth in range(10):
        chord=spans[:,-1]-spans[:,0]
        velocity=3*np.diff(spans,axis=1)
        speed=np.min((velocity*normalized(chord)[:,None,:]).sum(axis=2),axis=1)
        acceleration=np.max(np.linalg.norm(2*np.diff(velocity,axis=1),axis=2),axis=1)
        ok=(speed>0)&(speed**2>=minimum*acceleration)
        if ok.all():return
        a,b,c,d=spans[~ok].transpose(1,0,2)
        ab,bc,cd=(a+b)/2,(b+c)/2,(c+d)/2
        x,y=(ab+bc)/2,(bc+cd)/2
        mid=(x+y)/2
        spans=np.stack([a,ab,x,mid,mid,y,cd,d],axis=1).reshape(-1,4,3)
    if label=='Jacket':return _jacket_cross_enclosure(geometry,minimum,label)
    raise CoreRadiusError(f'{label} 實體曲線未能確認 R ≥ {minimum:g} mm。')

def _jacket_cross_enclosure(geometry,minimum,label):
    from math import comb
    from spline_spans import spans_from_controls
    spans=spans_from_controls(*geometry)[:,:,0]
    for _ in range(12):
        chord=spans[:,-1]-spans[:,0]
        norm=np.linalg.norm(chord,axis=1)
        direction=chord/np.maximum(norm[:,None],1e-30)
        v=3*np.diff(spans,axis=1)
        w=2*np.diff(v,axis=1)
        speed=np.min((v*direction[:,None,:]).sum(2),axis=1)
        # Coefficients of v(t)×a(t) in degree-three Bernstein basis.
        cross=np.zeros((len(spans),4,3))
        for i in range(3):
            for j in range(2):
                cross[:,i+j]+=comb(2,i)/comb(3,i+j)*np.cross(v[:,i],w[:,j])
        upper=np.linalg.norm(cross,axis=2).max(axis=1)
        ok=(speed>0)&(upper*minimum<=speed**3*(1.-1e-10))
        if ok.all():return
        if (~ok).sum()>4096:break
        a,c,d,e=spans[~ok].transpose(1,0,2)
        ac,cd,de=(a+c)/2,(c+d)/2,(d+e)/2
        x,y=(ac+cd)/2,(cd+de)/2
        mid=(x+y)/2
        spans=np.stack([a,ac,x,mid,mid,y,de,e],axis=1).reshape(-1,4,3)
    # A failed bound is not by itself a witnessed violation. Sample the
    # original exported-axis cubics, not the tiny subdivided spans.
    spans=spans_from_controls(*geometry)[:,:,0]
    v=3*np.diff(spans,axis=1)
    a=2*np.diff(v,axis=1)
    best=math.inf
    for t in np.linspace(0.,1.,17):
        u=1.-t
        vel=u*u*v[:,0]+2*u*t*v[:,1]+t*t*v[:,2]
        acc=u*a[:,0]+t*a[:,1]
        cross=np.linalg.norm(np.cross(vel,acc),axis=1)
        valid=cross>1.e-15
        if valid.any():
            radius=np.linalg.norm(vel[valid],axis=1)**3/cross[valid]
            best=min(best,float(radius.min()))
    if best+.001<minimum:
        raise CoreRadiusError(f'外被實體曲線取樣 R {best:.3f} mm，低於要求 R {minimum:g} mm。')
    raise CoreRadiusError(f'外被實體曲線未能確認 R ≥ {minimum:g} mm，未通過檢查。')


class FanRejected(ValueError):
    """The fitted spline failed even though the sampled path looked safe."""

def checked_lead(port,num,pins,length,r,turn,minimum,name):
    try:
        geometry=lead(port,num,sorted(pins).index(num),length,r,turn)
        if getattr(turn,'fan',None) or getattr(turn,'fold',False) or getattr(turn,'nodes',False):
            check_fan_spans(geometry,minimum,name)
        return geometry
    except ValueError as exc:
        if not (getattr(turn,'fan',None) or getattr(turn,'fold',False) or getattr(turn,'nodes',False)):raise
        raise FanRejected(f'{name} 第 {num} 孔｜'+str(exc).removeprefix(name+' ')) from exc

def preflight_fan(port,pins,turn,r,minimum,side):
    if getattr(turn,'fan',None) or getattr(turn,'fold',False) or getattr(turn,'nodes',False):
        from clearance import preflight
        wires={}
        for key,num in zip(CORE_KEYS,pins):
            name=side.upper()+'.'+key
            wires[name]=checked_lead(port,num,pins,turn.length,r,turn,minimum,name)
        try:preflight(wires,[port,port],r)
        except ValueError as exc:raise FanRejected(str(exc)) from exc

class Assembly(Route):
    def __init__(self,request):
        super().__init__(request)
        cfg,ports=self.inputs,self.ends
        if cfg.get('path_lock') and cfg.get('draft_route_r'):
            from ports import core_limit
            curve=self.spine.curve
            curve.check(0.,curve.length,core_limit(cfg))
        self.colors={}
        self.geometry={}
        if cfg.get('path_lock'):
            from bare import strands
            self.pair_details=[]
        for side,port in zip('AB',ports):
            pins=cfg['map_'+side.lower()]
            length=(self.a,self.b)['AB'.index(side)]
            if cfg.get('path_lock'):
                try:curves,cores=strands(request,side,self.spine.curve)
                except CoreRadiusError as exc:
                    exc.args=(side+' 端散線｜'+str(exc),)
                    raise
                except ValueError as exc:raise ValueError(side+' 端散線｜'+str(exc)) from exc
                self.geometry.update(curves)
                self.pair_details.append(dict(length=length,cut=self.cuts['AB'.index(side)].tolist(),cores=cores))
            for key,color,num in zip(__import__('ports').core_keys(cfg),core_colors(cfg),pins):
                name=side+'.'+key
                if not cfg.get('path_lock'):
                    self.geometry[name]=checked_lead(port,num,pins,length,self.r,
                        self.turns['AB'.index(side)],cfg.get('flex',6),name)
                self.colors[name]=color
        if cfg.get('path_lock'):
            from path_first import bundle
            self.bundle_note=bundle(cfg,self.cuts,{k:g[1][-1] for k,g in self.geometry.items()})
        self.colors['Jacket']=cfg.get('jacket','Jacket')
        try:self.geometry['Jacket']=self.jacket()
        except ValueError as exc:raise ValueError('中段外被｜'+str(exc)) from exc
        if any(getattr(t,'fold',False) or getattr(t,'nodes',False) for t in self.turns):
            from clearance import fold_check
            check_fan_spans(self.geometry['Jacket'],jacket_limit(cfg),'Jacket')
            fold_check(self)

    def shell(self,s):
        p,f=self.spine.frame(s)
        return np.stack([p@self.axes.T+self.origin,self.outer*f[:,:,0]@self.axes.T,
                         self.outer*f[:,:,2]@self.axes.T],axis=1)

    def jacket(self):
        # Adapt to bends. Refine until the outside profile and arc agree.
        from spline_spans import spans_from_controls
        from fixed_length import check_axis
        count=1 if self.spine.radius is None else max(8,math.ceil(self.main/10.))
        for _ in range(7):
            samples=np.linspace(0,self.main,count+1)
            if self.inputs.get('path_lock'):
                transitions=np.array(self.spine.curve.start)-self.a
                knots=(transitions[:,None]+np.array([-.03,0,.03])).ravel()
                knots=knots[(knots>0)&(knots<self.main)]
                # A rejoined lead and the jacket cap can differ by a few ulps.
                knots=knots[(knots>1.e-7)&(knots<self.main-1.e-7)]
                samples=np.unique(np.r_[samples,knots])
                samples=samples[np.r_[True,np.diff(samples)>1.e-7]]
            k,c=hermite(samples,self.shell,self.guided or self.spine.profile=='parallel-U')
            spans=spans_from_controls(k,c)
            if surface_error(self.shell,k,spans)<.002:
                try:
                    check_axis(spans,self.main)
                    return k,c
                except ValueError:pass
            count*=2
        raise ValueError('無法在輕量模型容差內表示主段彎曲')
