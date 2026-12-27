"""Experimental path-first mode. Coordinates in assembly mm."""
import math
import numpy as np
from ports import need,jacket_limit
from routing import unit,Guide

ROOT_MIN, ROOT_PREFERRED = 1., 2.

def compile_path(arms,minimum,compact=False,draft_points=None,continuous_u=False,layout_cap=None,sample=False,flat=None):
    # The two ends point away from their own connector.
    checked=[]
    for tag,source in zip('AB',arms):
        need(len(source)>=2,tag+' 尚未拉出第一段。')
        arm=list(source)
        origin=np.asarray(arm[0][0],float)
        axis=unit(np.asarray(arm[0][1],float))
        d=np.asarray(arm[1][0])-origin
        length=float(d@axis)
        error=float(np.linalg.norm(d-length*axis))
        need(length>=ROOT_MIN-1.e-9,f'{tag} 第一段 U {length:.4f} mm，須沿正向至少 1 mm。')
        need(error<=.05+1.e-9,f'{tag} 第一段側偏 {error:.4f} mm，請按「對正 {tag} 第一段」。')
        arm[0]=[origin,axis]
        arm[1]=[origin+axis*length,None]
        checked.append(arm)
    a,b=arms=checked
    x=np.array(a[-1][0]); y=np.array(b[-1][0])
    for tag,arm in zip('AB',arms):
        for i,(left,right) in enumerate(zip(arm,arm[1:]),1):
            need(math.dist(left[0],right[0])>=1.-1.e-9,f'{tag} 第 {i} 段僅 {math.dist(left[0],right[0]):.4f} mm，請拉至至少 1 mm。')
    gap=float(np.linalg.norm(y-x))
    if draft_points is not None:
        need(len(a)==2 and len(b)==2 and len(draft_points)<=4,'草稿點數錯誤。')
        nodes=a+[[q,None] for q in draft_points]+[[y,None],[b[0][0],-b[0][1]]]
        seam=-5
    else:
        need(gap<=30.,f'A/B 末端距離 {gap:.2f} mm，請沿走線拉近到 30 mm 內。')
        # The active arrow draws the next leg; it never locks the join tangent.
        if gap<1.:
            # A shared guide must not skew an arm consisting of its root alone.
            joint=x if len(a)==2 else y if len(b)==2 else (x+y)/2
            if len(a)==len(b)==2:
                off=np.linalg.norm(np.cross(x-y,b[0][1]))
                need(off<1.e-8,f'接合間距 {gap:.4f} mm，兩直出軸錯開。請在 A 或 B 定住後再拉第二段。')
            a=a[:-1]+[[joint,None]]
            b=b[:-1]
        else:
            chord=(y-x)/gap
            u=unit(x-np.array(a[-2][0]))
            v=unit(y-np.array(b[-2][0]))
            # Keep the straight/near-straight bridge; oblique joins get local fillets.
            aligned=min(u@chord,-v@chord)>.995
            a=a[:-1]+[[x,u if aligned else None]]
            b=b[:-1]+[[y,v if aligned else None]]
        seam=len(a)-1
        nodes=a+[[q,None if d is None else -np.array(d)] for q,d in b[::-1]]
    p=np.array([q for q,_ in nodes],float)
    ds=np.diff(p,axis=0)
    h=np.linalg.norm(ds,axis=1)
    need(h.min()>=1.-1.e-9,'接合後相鄰段不足 1 mm，請拉長接合前一段。')
    t=ds/h[:,None]
    parts=[]
    def emit(start,end,d,e,label,handle=None):
        l=np.linalg.norm(end-start)
        if l<1.e-7:return
        axis=(end-start)/l
        need(min(axis@d,axis@e)>-.001,label+' 指向背離這一段。')
        k=l/3 if handle is None else handle
        parts.append([label,np.stack([start,start+k*d,end-k*e,end]).tolist()])
    q=p[0]; direction=np.array(nodes[0][1])
    for tag,d,axis in [('A',t[0],direction),('B',t[-1],nodes[-1][1])]:
        need(d@axis>1-1.e-8,tag+' 接合後第一段方向異常，請加一段再接合。')
    offsets={}
    for i in range(1,len(p)-1):
        if nodes[i][1] is not None:
            continue
        angle=math.acos(np.clip(t[i-1]@t[i],-1.,1.))
        if angle>=math.pi-.01:continue
        ratio=math.tan(angle/2)
        if layout_cap is not None:need(1.<=layout_cap<=50.,'試畫圓角上限限 1–50 mm。')
        target=minimum*1.02*ratio
        cap=min((.85 if nodes[i-1][1] is not None else .49)*h[i-1],
                (.85 if nodes[i+1][1] is not None else .49)*h[i],
                (layout_cap if layout_cap is not None else max(13,minimum*1.2))*ratio)
        for link in ([h[0]] if i==1 else [])+([h[-1]] if i==len(p)-2 else []):
            keep=min(ROOT_PREFERRED,max(ROOT_MIN,link-(layout_cap*ratio if layout_cap else target)))
            cap=min(cap,link-keep)
        offsets[i]=(ratio,target,cap)
    special=1 if flat=='A' else len(p)-2 if flat=='B' else None
    if flat:
        need(sample and layout_cap and len(p)>=4 and special in offsets,'水平端須選樣品模式並指定其他彎圓角。')
        n=0 if flat=='A' else -1
        need(abs(h[n]-1.65)<1e-7 and abs(offsets[special][0]-1.)<1e-7,flat+' 水平 2 mm：請選該端轉折，直出欄填 1.65，下一段須垂直出線軸。此為轉折位置，實體零直出。')
    if sample and layout_cap is not None:
        # Consume exact setbacks on each shared segment, including a tangent-only join.
        for i,(ratio,target,cap) in offsets.items():
            if i==special:
                offsets[i]=(ratio,target,1.65)
                continue
            setback=layout_cap*ratio
            if i==1 or i==len(p)-2:
                tag,link=('A',h[0]) if i==1 else ('B',h[-1])
                need(link>=setback+ROOT_MIN-1e-8,f'{tag} 轉折 {i}｜首段需 {setback+ROOT_MIN:.2f} mm，目前 {link:.2f}。缺殼體出口淨空資料，逐芯根段固定 1 mm，不能驗零直出。請沿軸移此轉折。')
            offsets[i]=(ratio,target,setback)
        for i in range(1,len(h)-1):
            required=sum(offsets.get(k,(0,0,0))[2] for k in (i,i+1))
            if flat and special in (i,i+1):required+=1.6
            need(h[i]>=required-1e-8,f'轉折 {i} 至 {i+1} 過渡段 {h[i]:.3f} mm，指定 R{layout_cap:g} 需 {required:.3f} mm。請移相鄰控制點拉長這段至少 {required-h[i]:.3f} mm，延長尾段無效。')
    use_shared=any(r>1.e-8 and cap+1.e-9<minimum*r for r,_,cap in offsets.values())
    if use_shared:
        # The roundoffs share each straight segment; unequal angles do not use
        # equal space. Retain root and direction-anchor limits.
        shared={}
        for i,(r,target,_) in offsets.items():
            left,right=float(h[i-1]),float(h[i])
            if i==1:left-=min(ROOT_PREFERRED,max(ROOT_MIN,left-target))
            elif nodes[i-1][1] is not None:left*=.85
            else:left-=offsets.get(i-1,(0.,0.,0.))[1]+1.e-6
            if i==len(p)-2:right-=min(ROOT_PREFERRED,max(ROOT_MIN,right-target))
            elif nodes[i+1][1] is not None:right*=.85
            else:right-=offsets.get(i+1,(0.,0.,0.))[1]+1.e-6
            if r>1.e-8:shared[i]=min(target,left,right)
    else:shared={}
    skip=set()
    merged=[]
    for i in range(1,len(p)):
        label='A/B 接合' if seam<=i<=seam+(1 if gap<1. else 2) else f'第 {i} 段'
        spec=nodes[i][1]
        if spec is not None:
            d=unit(np.array(spec))
            emit(q,p[i],direction,d,label)
            q,direction=p[i],d
            continue
        if i in skip:continue
        if continuous_u and i+1 in offsets and t[i-1]@t[i+1]<-1+1.e-8:
            # Planar return between parallel tracks; the two control points
            # bound the loop's depth but are not separate fillet requirements.
            axis=t[i-1]
            delta=p[i+1]-p[i]
            lateral=delta-(delta@axis)*axis
            R=np.linalg.norm(lateral)/2
            dep=min(p[i]@axis,p[i+1]@axis)-R
            a=p[i]+(dep-p[i]@axis)*axis
            b=a+lateral
            following=(shared.get(i+2,offsets[i+2][2])
                       if i+2 in offsets else (ROOT_MIN if i+2==len(p)-1 else 0.))
            start_clear=ROOT_MIN if i==1 else 1.e-6
            if (R>=minimum*1.01 and np.linalg.norm(np.cross(a-q,axis))<1.e-6
                and direction@axis>1-1.e-8 and (a-q)@axis>=start_clear
                and (b-p[i+2])@axis>=max(following,0.)+1.e-6):
                mid=(a+b)/2+R*axis
                normal=lateral/(2*R)
                k=4*R*math.tan(math.pi/8)/3
                emit(q,a,direction,axis,label)
                emit(a,mid,axis,normal,f'U 型連續彎 {i}',k)
                emit(mid,b,normal,-axis,f'U 型連續彎 {i}',k)
                q,direction=b,-axis
                skip.add(i+1)
                merged.append(i)
                continue
        before,after=t[i-1],t[i]
        angle=math.acos(np.clip(before@after,-1.,1.))
        turn='A/B 接合' if seam<=i<=seam+(0 if gap<1. else 1) else f'轉折 {i}'
        if draft_points is not None:turn+=('（A 首彎）' if i==1 else '（B 首彎）' if i==len(p)-2 else f'（中間點 {i-1}）')
        need(angle<math.pi-.01,f'{turn} 原地反向，請拉開或側移活動末端。')
        offset=shared.get(i,offsets[i][2])
        if angle>1.e-7:
            need(offset>1.e-8,turn+f' 前後段 {h[i-1]:.3f}/{h[i]:.3f} mm，R {minimum:g} 單側需 {minimum*math.tan(angle/2):.3f} mm，另需相鄰彎空間。請移動此點。')
        entry=p[i]-offset*before
        exit=p[i]+offset*after
        emit(q,entry,direction,before,label)
        if angle>1.e-7:
            radius=offset/math.tan(angle/2)
            need(radius>=minimum,f'{turn} 空間不足：可用 R {radius:.2f} mm，設定 {minimum:g} mm。請拉長第 {i} 或 {i+1} 段。')
            if i==special:
                for ctrl in elbow(entry,before,after):
                    parts.append([turn,ctrl.tolist()])
            else:emit(entry,exit,before,after,turn,4*radius*math.tan(angle/4)/3)
        q,direction=exit,after
    need(not continuous_u or merged,'找不到能在原骨架深度內接妥的連續 U 彎。')
    curve=Curve(parts)
    curve.check(0.,curve.length,minimum)
    roots=[root_run(curve,side) for side in ('A','B')]
    need(all(k==flat or l>=ROOT_MIN-1.e-7 for k,l in zip('AB',roots)),'A/B 接頭根部至少保留 1 mm 直段。')
    return dict(roots=roots,compact=compact,continuous_u=merged,parts=parts,length=curve.length,path=curve.at(np.linspace(0,curve.length,257))[0].tolist())

def strips(parts,limit):
    # Split the forbidden jacket intervals between the exposed ends.
    # Candidate order favours the longest uninterrupted feasible jacket.
    curve=Curve(parts)
    blocked=[]
    for stations,k in zip(curve.arc,curve.peak):
        if k.max()*limit>1.:
            blocked.append((float(stations[0]),float(stations[-1])))
    pairs=[]
    for i in range(len(blocked)+1):
        left=blocked[i-1][1] if i else 0.
        right=curve.length-blocked[i][0] if i<len(blocked) else 0.
        for extra in (2.,4.,1.):
            a,b=(max(20.,math.ceil(x+extra)) if x else 22. for x in (left,right))
            if max(a,b)<=100 and curve.length-a-b>=10 and (a,b) not in pairs:pairs.append((a,b))
    if not blocked:
        for a,b in ((20.,20.),(26.,26.),(32.,32.)):
            if curve.length-a-b>=10 and (a,b) not in pairs:pairs.append((a,b))
    if blocked:pairs.sort(key=lambda pair:(sum(pair),max(pair)))
    # Prefer a cut in the straight immediately after the first exposed corner.
    turns=[(arc[0],arc[-1]) for arc,k in zip(curve.arc,curve.peak) if k.max()>1e-6]
    if len(turns)>=2:
        a,b=max(22,math.ceil(turns[0][1]+3)),max(22,math.ceil(curve.length-turns[-1][0]+3))
        if max(a,b)<=100 and curve.length-a-b>=10 and (a,b) not in pairs:
            try:curve.check(a,curve.length-b,limit)
            except ValueError:pass
            else:pairs.insert(0,(a,b))
    if len(turns)>=2:
        # A pair of successive bends may return along the connector axis.
        tail=[]
        for rev in (False,True):
            s=turns[-2][0] if rev else turns[1][1]
            _,directions=curve.at([curve.length if rev else 0.,s])
            tail.append(math.ceil((curve.length-s if rev else s)+19) if directions[0]@directions[1]<-.96 else 22)
        for index in sorted(range(2),key=lambda i:-tail[i]):
            candidate=[22,22]
            candidate[index]=tail[index]
            if 22<tail[index]<=100 and curve.length-sum(candidate)>=10:
                try:curve.check(candidate[0],curve.length-candidate[1],limit)
                except ValueError:pass
                else:pairs.insert(0 if len(turns)==2 else 1,tuple(candidate))
    trial=[(15.,15.)]
    if len(turns)>=2:
        left,right=math.ceil(turns[0][1]+3),math.ceil(curve.length-turns[-1][0]+3)
        for a,b in ((left,15),(15,right)):
            if 15<=min(a,b) and max(a,b)<=100 and curve.length-a-b>=10:trial.append((a,b))
    return list(dict.fromkeys(trial+[(17.,17.),(19.,19.)]+pairs[:8]))

class Curve:
    def __init__(self,parts):
        self.labels=[p[0] for p in parts]
        self.ctrl=np.array([p[1] for p in parts])
        self.grid=np.linspace(0.,1.,4097)
        self.arc=[]
        self.peak=[]
        self.start=[0.]
        for i,c in enumerate(self.ctrl):
            x,d,dd=self.eval(c,self.grid)
            v=np.linalg.norm(d,axis=1)
            need(v.min()>1e-6,self.labels[i]+' 退化。')
            self.peak.append(np.linalg.norm(np.cross(d,dd),axis=1)/v**3)
            self.arc.append(self.start[-1]+np.r_[0.,np.cumsum((v[1:]+v[:-1])/8192)])
            self.start.append(float(self.arc[-1][-1]))
        self.length=self.start[-1]
    @staticmethod
    def eval(c,t):
        a,b,d,e=c
        f=3*(b-a);g=3*(d-2*b+a);j=e-3*d+3*b-a
        t=t[:,None]
        return a+t*(f+t*(g+t*j)),f+t*(2*g+t*3*j),2*g+t*6*j
    def at(self,s):
        s=np.clip(np.atleast_1d(s),0,self.length)
        idx=np.searchsorted(self.start[1:-1],s)
        p=np.empty((len(s),3));v=np.empty_like(p)
        for i in np.unique(idx):
            mask=idx==i
            p[mask],v[mask],_=self.eval(self.ctrl[i],np.interp(s[mask],self.arc[i],self.grid))
        return p,v/np.linalg.norm(v,axis=1)[:,None]
    def worst_bend(self,lo,hi):
        peak=0.
        location=None
        for i,(s,k) in enumerate(zip(self.arc,self.peak)):
            left,right=np.searchsorted(s,[lo,hi],side='left')
            if right<len(s) and s[right]<=hi:right+=1
            if left>=right:continue
            j=int(left+np.argmax(k[left:right]))
            if k[j]>peak:
                peak=float(k[j])
                location=dict(segment=self.labels[i],index=i,station_mm=float(s[j]),
                              point=self.eval(self.ctrl[i],self.grid[j:j+1])[0][0].tolist(),radius_mm=1./peak)
        return location if peak>1e-10 else None

    def check(self,lo,hi,minimum):
        peak=self.worst_bend(lo,hi)
        if peak is None:return None
        radius=peak['radius_mm']
        if radius<minimum:
            error=ValueError(f"{peak['segment']} R {radius:.3f} mm 未達 {minimum:g} mm，差 {minimum-radius:.3f} mm。請拉開此彎相鄰點。")
            error.bend={**peak,'required_mm':minimum}
            raise error
        return radius

def elbow(start,u,v):
    # Four tangent cubic spans. The control hull is bounded by the exit plane + 1.65.
    a=np.linspace(0,math.pi/2,5)[:,None]
    q=start+1.65*(np.sin(a)*u+(1.-np.cos(a))*v)
    h=(1.65*4/3*math.tan(math.pi/32))*(np.cos(a)*u+np.sin(a)*v)
    return np.stack((q[:-1],q[:-1]+h[:-1],q[1:]-h[1:],q[1:]),axis=1)

def flat_frame(curve,side,port):
    c=curve.ctrl if side=='A' else curve.ctrl[::-1,::-1]
    need(len(c)>=5,side+' 水平端需要四段相切弧及後續直段。')
    a=np.asarray(port['center']);u=np.asarray(port['exit']);w=np.asarray(port['row'])
    v=unit(c[4,-1]-c[4,0])
    need(abs(u@v)<1e-7 and abs(w@v)<1e-7 and abs(w@u)<1e-7 and np.max(np.abs(c[:4]-elbow(a,u,v)))<1e-6,side+' 水平彎需單層，轉向須垂直孔排與接頭軸，不能偏轉。')
    need((c[4,-1]-c[4,0])@v>=1.59 and np.max(abs((c[4]-c[4,0])@u))<1.e-7,'水平端彎後直段不足 1.6 mm。')
    return u,v,w

def root_run(curve,side):
    control=curve.ctrl if side=='A' else curve.ctrl[::-1,::-1]
    direction=unit(control[0,1]-control[0,0])
    length=0.
    for c in control:
        if np.linalg.norm(np.cross(c-c[0],direction),axis=1).max()>1.e-7:
            break
        length+=float((c[-1]-c[0])@direction)
    return length

class Tail:
    nodes=True
    fold=False
    fan=None
    gather=0.
    pin_straight=ROOT_MIN
    straight=16.
    rotation=Guide.rotation
    def __init__(self,curve,side,length,port,flat=False):
        self.curve,self.side,self.length=curve,side,length
        self.axis=np.array(port['exit'])
        p,v=self.at(np.linspace(0,length,513))
        # Locked tails use transported strand frames, including on the return leg.
        if flat:flat_frame(curve,side,port)
        else:need(root_run(curve,side)>=ROOT_MIN-1.e-7,side+' 請在第一彎前保留 1 mm 直段。')
        self.cut,self.normal=p[-1],v[-1]
        self.angle=math.acos(np.clip(self.axis@self.normal,-1,1))
        joins=np.array(curve.start)
        if side=='B':joins=curve.length-joins
        self.joints=joins[(joins>16)&(joins<length)]
        self.breaks=np.array([16.,length-1.25])
    def at(self,s):
        if self.side=='A':return self.curve.at(s)
        p,v=self.curve.at(self.curve.length-np.array(s))
        return p,-v
    def sample(self,s):
        p,v=self.at(s)
        return p,v,self.rotation(v)

class Window:
    profile='locked'
    zone='外被'
    def __init__(self,curve,start,length,r):
        self.curve,self.start,self.length=curve,start,length
        self.s=np.linspace(0,length,513)
        try:
            self.radius=curve.check(start,start+length,r)
        except ValueError as exc:
            if hasattr(exc,'bend'):exc.route_issue=dict(exc.bend,kind='jacket')
            raise
        _,v=curve.at(start+self.s)
        self.up=np.eye(3)[np.argmin(abs(v).max(0))]
        need(np.max(abs(v@self.up))<.99,'外被截面方向奇異，試作不支援此立體路徑。')
    def evaluate(self,t):return self.curve.at(self.start+t*self.length)[0]
    def frame(self,s):
        p,v=self.curve.at(self.start+s)
        x=np.cross(v,self.up)
        x/=np.linalg.norm(x,axis=1)[:,None]
        return p,np.stack([x,v,np.cross(x,v)],axis=2)

def apply(route,cfg):
    curve=Curve(cfg['path_lock'])
    route.guided=True
    route.main=curve.length-route.a-route.b
    need(route.main>0,'兩端剝除範圍重疊或倒置。')
    need(route.main>=10,'外被不足 10 mm。')
    try:route.spine=Window(curve,route.a,route.main,jacket_limit(cfg))
    except ValueError as exc:raise ValueError('中段外被｜'+str(exc)) from exc
    route.turns=[Tail(curve,k,l,e,k==cfg.get('flat_end')) for k,l,e in zip('AB',(route.a,route.b),route.ends)]
    route.cuts=[t.cut for t in route.turns]
    route.origin=np.zeros(3);route.axes=np.eye(3)
    route.directions=np.eye(3)[[0,2]]
    route.detours=[];route.tested=1

def bundle(cfg,cuts,caps):
    r=cfg.get('wire',.7)/2
    # Triangle circumradius plus one pair envelope, valid for every phase.
    required=2*((4*r+.048)/math.sqrt(3.)+2*r+.006)
    for k,c in caps.items():
        cut=cuts['AB'.index(k[0])]
        required=max(required,2*(np.linalg.norm(c[0]-cut)+max(r,np.linalg.norm(c[1:],ord=2))))
    limit=cfg.get('usable_id')
    title=f'{"五對有效芯" if cfg.get("cable_type")=="28-6P" else "三對"}包絡需內徑 ≥ {math.ceil(required*1000)/1000:.3f} mm。'
    need(required<=cfg.get('od',4.1),title+'超過成品外徑。')
    if cfg.get('cable_type')=='28-3P':
        need(required<=3.10,title+'超過扣外被試算上限 3.10 mm。')
        if limit is not None:need(limit<=3.10,'有效內徑不可大於扣外被上限 3.10 mm。')
        else:return title+'僅核對扣外被上限 3.10 mm，未扣屏蔽及包帶，有效內徑未驗。'
    if limit is None:return title+'有效內徑未提供，僅示意，未驗內部容納。'
    need(0<limit<cfg.get('od',4.1) and required<=limit,title+f'指定有效內徑 {limit:g} mm 不合。')
    return title+f'已核對輸入內徑 {limit:g} mm。'

def stations(req):
    """Same analytic cubic derivatives and arc grid as Curve.check; advisory only."""
    c=Curve(req['parts'])
    a,b=req['cuts'];end=c.length-b
    need(0<=a<end<=c.length,'A/B 剝除範圍重疊或倒置，請縮短剝長。')
    report=[]
    peak=None
    for i,(name,s,k) in enumerate(zip(c.labels,c.arc,c.peak)):
        if k.max()<1.e-8:continue
        cross=any(s[0]<q<s[-1] for q in (a,end))
        for kind,l,h in [('A 散線',0,a),('外皮',a,end),('B 散線',end,c.length)]:
            lo=max(l,float(s[0]));hi=min(h,float(s[-1]))
            if hi<=lo:continue
            idx=np.flatnonzero((s>=lo)&(s<=hi))
            pts=np.r_[lo,s[idx],hi]
            _,v,w=c.eval(c.ctrl[i],np.interp(pts,s,c.grid))
            curv=np.linalg.norm(np.cross(v,w),axis=1)/np.linalg.norm(v,axis=1)**3
            j=int(curv.argmax())
            if curv[j]<1.e-9:continue
            r=float(1/curv[j]);at=float(pts[j])
            fail=kind=='外皮' and r<req['limit']
            rule=('模型外皮 R≥%g'%req['limit'] if kind=='外皮' else '單芯另驗')
            msg=f"{name} {'跨剝口·' if cross else ''}{kind}｜從 A {at:.3f} mm（距 B {c.length-at:.3f} mm），中心線取樣 R {r:.3f} mm（{rule}）"
            if fail and (not peak or r<peak['r']):peak=dict(r=r,point=c.eval(c.ctrl[i],np.array([np.interp(at,s,c.grid)]))[0][0].tolist())
            if fail:msg+=" 未達；可先預覽順線，或移動任一剝口使此處落在散線內"
            report.append((not fail,msg))
    return dict(cuts=c.at([a,end])[0].tolist(),notes=[m for _,m in sorted(report,key=lambda q:q[0])],peak=peak)
