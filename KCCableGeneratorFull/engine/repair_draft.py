'''Repair a drawn route without treating every construction point as mandatory.'''
import math
import numpy as np
from bend import Assembly
from path_first import Curve
from ports import core_limit,jacket_limit,validate
from seam50 import metrics
from tail_protection import TailProtection

def steering_candidates(old,labels,a,b,jr,cr,protected=None):
    """Rotate shared handles; never translate a drawn waypoint or turn a connector."""
    grid=np.linspace(0,1,49)
    us=np.linspace(0,1,21)
    matrix=np.stack([(1-us)**3,3*us*(1-us)**2,3*us**2*(1-us),us**3],axis=1)
    speed_grid=np.linspace(0,1,65)
    def length(c):
        return sum(float(np.trapezoid(np.linalg.norm(Curve.eval(p,speed_grid)[1],axis=1),speed_grid)) for p in c)
    base_len=length(old)
    start,_=metrics(old,a,b,jr,cr,grid)
    def rank(c):
        if protected is not None and not protected.structural_match([[n,v.tolist()] for n,v in zip(labels,c)]):
            return (math.inf,)*4
        # Same parameter is a conservative bound on nearest-path displacement.
        displacement=float(np.linalg.norm(matrix@(c-old),axis=2).max())
        if displacement>3.:return (math.inf,)*4
        m,_=metrics(c,a,b,jr,cr,grid)
        deficit=[max(0.,r-1.) for r in m[1:]]
        return (sum(deficit)+max(deficit),max(deficit),abs(length(c)-base_len),displacement)
    base_cost=rank(old)
    beam=[(base_cost,old)]
    tried=[]
    def extend(variants):
        nonlocal beam
        by_cost=[]
        for c in variants:
            cost=rank(c)
            if math.isfinite(cost[0]):
                by_cost.append((cost,c))
                if cost[:2]<base_cost[:2]:tried.append((cost,c))
        unique={}
        for cost,c in sorted(beam+by_cost,key=lambda k:k[0]):
            unique.setdefault(c.round(6).tobytes(),(cost,c))
            if len(unique)>=4:break
        beam=list(unique.values())
    # Repair the two first bends independently before spending the search on middle joins.
    # Work B reversed locally; keep connector straight roots and both waypoint positions intact.
    def end_bends(cur,reverse):
        c=cur[::-1,::-1] if reverse else cur
        q=c[1,3]; start=c[1,0]; stop=c[2,3]
        h=np.linalg.norm(q-start); hh=np.linalg.norm(stop-q)
        axis=c[1,1]-start; al=np.linalg.norm(axis)
        old_v=q-c[1,2]; vl=np.linalg.norm(old_v)
        if min(h,hh,al,vl)<1.e-8:return []
        axis/=al; old_v/=vl
        left=(q-start)/h; right=(stop-q)/hh
        def radius(pair):
            worst=0.
            for curve in pair:
                _,v,dd=Curve.eval(curve,grid)
                speed=np.linalg.norm(v,axis=1)
                if min(speed)<1.e-6:return math.inf
                worst=max(worst,float((np.linalg.norm(np.cross(v,dd),axis=1)/speed**3).max()))
            return worst
        out=[]
        old_peak=radius(c[1:3])
        for direction in (old_v,.7*old_v+.3*left,.5*old_v+.5*left,.4*left+.6*right,.65*left+.35*right):
            u=direction/np.linalg.norm(direction)
            if min(u@left,u@right)<-.06 and np.linalg.norm(u-old_v)>1.e-7:continue
            for l in (al,.23*h,.33*h,.43*h,.55*h):
                for h2 in (vl,.16*h,.27*h,.39*h):
                    z=c.copy()
                    z[1,1]=start+l*axis
                    z[1,2]=q-h2*u
                    z[2,1]=q+min(hh*.42,max(hh*.12,np.linalg.norm(c[2,1]-q)))*u
                    k=radius(z[1:3])
                    if k>=old_peak-1.e-5:continue
                    cc=z[::-1,::-1].copy() if reverse else z
                    if not math.isfinite(rank(cc)[0]):continue
                    out.append((max(0.,cr*k-1.),rank(cc),cc))
        return [v[2] for v in sorted(out,key=lambda v:v[:2])[:5]]
    if len(old)>=4:
        def roots():
            left=end_bends(old,False)
            right=end_bends(old,True)
            yield from left
            yield from right
            for aa in left:
                for bb in right:
                    c=aa.copy()
                    # When the route has only two curved spans, the A/B edits overlap.
                    # Those geometries use single-ended candidates, never overwrite shared handles.
                    if len(c)<6:continue
                    if len(c)==6:
                        c[-3,2]=bb[-3,2];c[-2]=bb[-2]
                    else:c[-3:-1]=bb[-3:-1]
                    yield c
        extend(roots())
    for i in range(1,len(old)-2):
        q=old[i,3]; left=q-old[i,0]; right=old[i+1,3]-q
        ll,rr=np.linalg.norm(left),np.linalg.norm(right)
        if min(ll,rr)<1.e-7:continue
        left/=ll;right/=rr
        # A near U-turn may be intentional; don't point the seam through the return leg.
        if left@right<-.75:continue
        def rotated():
            for _,cur in beam:
                near=q-cur[i,2]
                if np.linalg.norm(near)<1.e-7:continue
                near/=np.linalg.norm(near)
                for w in (.25,.5,.75):
                    mean=(1.-w)*left+w*right
                    if np.linalg.norm(mean)<1.e-7:continue
                    mean/=np.linalg.norm(mean)
                    for mix in (.55,1.):
                        u=(1.-mix)*near+mix*mean
                        if np.linalg.norm(u)<1.e-7:continue
                        u/=np.linalg.norm(u)
                        if min(u@left,u@right)<-.01:continue
                        for li in (.17,.28,.42):
                            for ri in (.17,.28,.42):
                                c=cur.copy()
                                c[i,2]=q-li*ll*u
                                c[i+1,1]=q+ri*rr*u
                                yield c
        extend(rotated())
    ranked=sorted(tried,key=lambda k:k[0])
    base_hi,_=metrics(old,a,b,jr,cr,speed_grid)
    def gain(m):
        ds=[max(0.,r-1.) for r in m[1:]]
        return sum(ds)+max(ds)
    result=[]
    sig=set()
    for _,c in ranked:
        key=c.round(6).tobytes()
        if key in sig:continue
        sig.add(key)
        m,_=metrics(c,a,b,jr,cr,speed_grid)
        if gain(m)>=gain(base_hi)-.002:continue
        result.append(c)
        if len(result)>=12:break
    return result

def repair(job,locked,initial='',max_extra=3.):
    cfg=job['cfg']; ends=job['ends']; parts=cfg['path_lock']; base=Curve(parts)
    a,b=cfg['a'],cfg['b']; jr,cr=jacket_limit(cfg),core_limit(cfg)
    old=base.ctrl
    protected=TailProtection(job,base)
    if cfg.get('cable_type')=='28-6P' and not locked:
        from bend import CoreRadiusError
        try: Assembly(job)
        except CoreRadiusError as exc:
            loc=getattr(exc,'location',{})
            if loc.get('side')=='B' and loc.get('label','').startswith('B 散線端'):
                from tail_offset import suggest
                candidate=suggest(job,base,locked,max_extra)
                candidate=protected.filter_options(candidate)
                if candidate:return candidate
        except ValueError:pass
    locks=np.array(locked,float).reshape(-1,3)
    # Preserve connector roots, terminal tail tips, and every named must-pass point.
    def hard(q,left,right):
        return left.endswith('根部') or right.endswith('根部') or (
            left.startswith('中段') != right.startswith('中段')) or (
            len(locks) and np.min(np.linalg.norm(locks-q,axis=1))<1.e-6)
    anchors=[np.array(q) for q,l,r in zip(old[:-1,-1],base.labels,base.labels[1:]) if hard(q,l,r)]
    roots={0,len(old)-1}
    soft=[i for i in range(1,len(old)-2) if not hard(old[i,3],base.labels[i],base.labels[i+1])]
    grid=np.linspace(0,1,65)
    raw=[(old.copy(),list(base.labels),0)]
    for i in soft:
        q=old[i,3]
        for mix in (.25,.5):
            shift=(.5*(old[i,0]+old[i+1,3])-q)*mix
            if np.linalg.norm(shift)>3:continue
            c=old.copy();c[i,2:]+=shift;c[i+1,:2]+=shift
            raw.append((c,list(base.labels),1))
        left,right=old[i:i+2]
        q0,q1=left[0],right[3]
        chord=float(np.linalg.norm(q1-q0))
        if chord<1:continue
        u=left[1]-q0;v=q1-right[2]
        if min(np.linalg.norm(u),np.linalg.norm(v))<1.e-8:continue
        u/=np.linalg.norm(u);v/=np.linalg.norm(v)
        for scale in (.24,.34,.44,.56):
            c=np.array([q0,q0+scale*chord*u,q1-scale*chord*v,q1])
            raw.append((np.concatenate((old[:i],c[None],old[i+2:])),
                        [*base.labels[:i],base.labels[i],*base.labels[i+2:]],1))
    # Collapse two adjacent non-required joints into one broad bend.
    for i in soft:
        if i+1 not in soft:continue
        q0,q1=old[i,0],old[i+2,3]
        u=old[i,1]-q0;v=q1-old[i+2,2]
        span=float(np.linalg.norm(q1-q0))
        if min(span,np.linalg.norm(u),np.linalg.norm(v))<1.e-8:continue
        for h in (.28,.42,.56):
            c=np.array([q0,q0+h*span*u/np.linalg.norm(u),q1-h*span*v/np.linalg.norm(v),q1])
            raw.append((np.concatenate((old[:i],c[None],old[i+3:])),
                        [*base.labels[:i],base.labels[i],*base.labels[i+3:]],2))
    # Both first bends can fail in sequence. Try local handle pairs before moving locked points.
    for ia in (1.05,1.15,1.3,1.55,1.8,2.):
        for ib in (1.,1.08,1.2,1.35,1.6,1.9):
            if len(old)<4:continue
            c=old.copy()
            c[1,1]=old[1,0]+ia*(old[1,1]-old[1,0])
            c[-2,2]=old[-2,3]+ib*(old[-2,2]-old[-2,3])
            raw.append((c,list(base.labels),0))
    for i in range(1,len(old)-1):
        if i in roots:continue
        for h,k in ((1,0),(2,3)):
            for s in (.8,1.2,1.5,1.8):
                c=old.copy();c[i,h]=c[i,k]+s*(c[i,h]-c[i,k]);raw.append((c,list(base.labels),0))
    steered=steering_candidates(old,base.labels,a,b,jr,cr,protected)
    raw.extend((c,list(base.labels),0) for c in steered)
    # Rank bounded drafts from their centerline. Passing this is not approval.
    shortlist=[]
    for c,labels,edit in raw[1:]:
        m,_=metrics(c,a,b,jr,cr,grid)
        if m[0]<=1.025:
            shortlist.append((m,c,labels,edit))
    orig=base.at(np.linspace(0,base.length,257))[0]
    pool=[]
    for _,c,labels,edit in sorted(shortlist,key=lambda r:(r[0][0],r[2]!=base.labels,r[0][1]+r[0][2])):
        path=[[n,v.tolist()] for n,v in zip(labels,c)]
        if not protected.structural_match(path):continue
        try:
            q=Curve(path)
            if q.length-a-b<10 or q.length>base.length+max_extra+1.e-7:continue
            q.check(0,q.length,cr);q.check(a,q.length-b,jr)
        except ValueError:continue
        if any(np.min(np.linalg.norm(q.ctrl[:,0]-x,axis=1))>1.e-7 for x in anchors):continue
        pts=q.at(np.linspace(0,q.length,257))[0]
        # Symmetric sampled deviation. Guard the route corridor; do not invent a wide detour.
        ds=np.linalg.norm(pts[:,None]-orig,axis=2)
        shift=float(max(ds.min(0).max(),ds.min(1).max()))
        if shift>3.:continue
        delta=float(q.length-base.length)
        pool.append(((delta>1.e-7,max(0.,delta),shift),q,path,pts,edit))
    reason=initial
    try:validate(cfg,ends);Assembly(job)
    except ValueError as exc:original_reason=str(exc)
    else:original_reason=''
    for score,q,path,pts,edit in sorted(pool,key=lambda r:r[0])[:24]:
        trial=dict(cfg,path_lock=path)
        try:validate(trial,ends);Assembly(dict(job,cfg=trial))
        except ValueError as e:reason=str(e);continue
        _,after=metrics(q.ctrl,a,b,jr,cr,q.grid)
        if after is None or not protected.matches(path,q):continue
        return dict(before=dict(point=orig[0].tolist()),options=[dict(parts=path,after=after,
            path=pts.tolist(),length=float(q.length),delta=float(q.length-base.length),
            shift=score[2],jacket_ok=True,whole=True,edited=edit)])
    # Previously proven fixed-anchor repair remains available for harder
    # multi-seam cases. It moves handles, not the marked anchors.
    from seam50 import suggest
    try:legacy=suggest(dict(job=job))
    except ValueError as exc:
        if not reason:reason=str(exc)
    else:
        for item in sorted(legacy['options'],key=lambda x:(max(0.,x['length']-base.length),x['shift']))[:16]:
            pos=item['parts']
            if not protected.structural_match(pos):continue
            if not item['jacket_ok'] or item['length']>base.length+max_extra+1.e-7:continue
            try:
                q=Curve(pos);q.check(0,q.length,cr)
                trial=dict(cfg,path_lock=pos);validate(trial,ends);Assembly(dict(job,cfg=trial))
            except ValueError as exc:
                reason=str(exc)
                continue
            if not protected.matches(pos,q):continue
            item.update(whole=True,edited=0,delta=float(q.length-base.length))
            return dict(before=legacy['before'],options=[item])
    # Keep existing successful results. Try the soft-route pilot before
    # the expensive fixed-anchor fallback if the original was not verified.
    if original_reason and soft:
        from soft_route import suggestion
        answer=suggestion(job,base,anchors,max_extra,jr,cr)
        if answer and protected.matches(answer['parts'],require_all_loose=bool(answer.get('partial'))):
            return dict(before=dict(point=orig[0].tolist()),options=[answer])
    # Preview-only fallback: choose a genuine improvement, never mark it verified.
    start,_=metrics(old,a,b,jr,cr,base.grid)
    def loss(m):
        d=[max(0.,v-1.) for v in m[1:]]
        return sum(d)+max(d)
    partial=[]
    for c in steered:
        parts=[[n,v.tolist()] for n,v in zip(base.labels,c)]
        try:q=Curve(parts)
        except ValueError:continue
        if q.length-a-b<10 or q.length>base.length+max_extra+1.e-7:continue
        m,after=metrics(c,a,b,jr,cr,q.grid)
        if after is None or loss(m)>=loss(start)-.002:continue
        partial.append((loss(m),abs(q.length-base.length),q,parts,after))
    from seam_guard56 import regression
    orange=None
    for _,_,q,parts,after in sorted(partial,key=lambda v:v[:2]):
        if regression(base,q,a,b,jr,cr) or not protected.matches(parts,q,require_all_loose=True):continue
        trial=dict(cfg,path_lock=parts)
        try:validate(trial,ends);Assembly(dict(job,cfg=trial))
        except ValueError as exc:why=str(exc)
        else:continue
        orange=dict(parts=parts,after=after,path=q.at(np.linspace(0,q.length,257))[0].tolist(),
            length=float(q.length),delta=float(q.length-base.length),partial=True,jacket_ok=False,whole=True,issue=why)
        break
    if orange:
        from route_refit import candidates
        answer=next((option for option in candidates(job,base,q.ctrl,max_extra,jr,cr)
                     if protected.matches(option['parts'],require_all_loose=bool(option.get('partial')))),orange)
        if answer is orange and cfg.get('cable_type')=='28-6P':
            # The first check can stop at the jacket. Retry the B-end
            # recovery only when a jacket-corrected route exposes its error.
            from bend import CoreRadiusError
            from tail_offset import suggest as recover_tail
            try:
                q.check(a,q.length-b,jr)
                Assembly(dict(job,cfg=dict(cfg,path_lock=parts)))
            except CoreRadiusError as exc:
                mark=getattr(exc,'location',{}) or {}
                left=max_extra-(q.length-base.length)
                if mark.get('side')=='B' and left>=0:
                    repaired=recover_tail(dict(job,cfg=dict(cfg,path_lock=parts)),q,locked,left)
                    if repaired:
                        picked=repaired['options'][0]
                        moved=np.asarray(picked['path'])
                        ds=np.linalg.norm(moved[:,None]-orig,axis=2)
                        shift=float(max(ds.min(0).max(),ds.min(1).max()))
                        delta=picked['length']-base.length
                        if shift<=5 and delta<=max_extra+1e-7 and protected.matches(picked['parts'],require_all_loose=bool(picked.get('partial'))):
                            picked.update(shift=shift,delta=delta)
                            answer=picked
            except ValueError:pass
        return dict(before=dict(point=orig[0].tolist()),options=[answer])
    raise ValueError('未找到完整通過的順線，已保留草稿、已驗收散線與必經點。'+(' 原路卡點：'+original_reason if original_reason else '')+(' 候選卡點：'+reason if reason and reason!=original_reason else ''))
