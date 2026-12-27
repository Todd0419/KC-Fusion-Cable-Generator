'''Shared 3D Bezier control-hull bounds for STEP and line preview.'''
import itertools
import numpy as np
from spline_spans import spans_from_controls
from types import SimpleNamespace

def require(ok,msg):
    if not ok:raise ValueError(msg)

def split(p):
    a,b,c,d = p.transpose(1,0,2,3)
    ab,bc,cd = (a+b)/2,(b+c)/2,(c+d)/2
    x,z = (ab+bc)/2,(bc+cd)/2
    mid = (x+z)/2
    return np.stack([a,ab,x,mid,mid,z,cd,d],axis=1).reshape(-1,4,3,3)

def bounds(p,layout):
    # Each section is c(t)+u(t)cos(theta)+v(t)sin(theta).
    # The spectral norm is convex, so its maximum over the four control
    # matrices bounds every radius in the span, including between stations.
    center,uv = p[:,:,0],p[:,:,1:]
    radius = np.linalg.svd(uv,compute_uv=False)[:,: ,0].max(axis=1)+1.e-6
    require(radius.max() < layout.r+.001,'局部截面變形過大')
    # Integrate the reconstructed centreline speed by Gaussian quadrature.
    t,w = np.polynomial.legendre.leggauss(6)
    t=(t+1)/2
    deriv = 3*np.stack([(1-t)**2,2*t*(1-t),t**2],axis=1) @ np.diff(center,axis=1)
    length = np.sum(np.linalg.norm(deriv,axis=2) @ (w/2))
    return center,radius,float(length)

def dot(x,y):
    return np.sum(x*y,axis=-1)

def refine_contact(a,b,depth=0):
    # Project the full cubic tube, including the actual fitted radial vectors.
    # A negative envelope bound is inconclusive, never an overlap verdict.
    require(len(a)<=65536,'芯間距細分超限，未確認。')
    ca,cb=a[:,:,0],b[:,:,0]
    delta=(cb[:,0]+cb[:,-1]-ca[:,0]-ca[:,-1])*.5
    da,db=ca[:,-1]-ca[:,0],cb[:,-1]-cb[:,0]
    axis=da+np.where(dot(da,db)[:,None]<0,-db,db)
    def project(d):
        n=d/np.maximum(np.linalg.norm(d,axis=1,keepdims=True),1.e-20)
        def extent(p,sign):
            q=p@n[:,:,None][:,None]
            q=q[...,0]
            return (sign*q[:,:,0]+np.linalg.norm(q[:,:,1:],axis=2)).max(1)
        return -extent(a,1)-extent(b,-1)-1.e-9
    lower=np.maximum(project(delta),project(delta-axis*(dot(delta,axis)/np.maximum(dot(axis,axis),1.e-24))[:,None]))
    for c,t,d in ((ca,cb,db),(cb,ca,da)):
        for i in (0,-1):
            u=c[:,i]-t[:,0]
            z=d*np.clip(dot(u,d)/np.maximum(dot(d,d),1.e-24),0.,1.)[:,None]-u
            lower=np.maximum(lower,project(z if c is ca else -z))
    need=lower<0
    if not need.any():return float(lower.min())
    # Exact separating coordinate plane for constant straight sections.
    # Use rationals to avoid rounding a tiny overlap to zero.
    from fractions import Fraction
    for k in range(3):
        x,y=a[:,:,:,k],b[:,:,:,k]
        mask=need & (np.ptp(x,axis=1)==0).all(1) & (np.ptp(y,axis=1)==0).all(1)
        for i in np.flatnonzero(mask):
            p,u,v=map(Fraction,x[i,0])
            q,w,z=map(Fraction,y[i,0])
            r,s=u*u+v*v,w*w+z*z
            diff=(q-p)**2-r-s
            if diff>=0 and diff**2>=4*r*s:
                need[i]=False
                lower[i]=0.
    if not need.any():return float(lower.min())
    require(depth<7,'芯線可能互穿，細分後仍無法確認不穿透。')
    require(need.sum()<=16384,'芯間距細分超限，未確認。')
    aa,bb=split(a[need]),split(b[need])
    return min(float(lower[~need].min(initial=np.inf)),
               refine_contact(np.repeat(aa,2,axis=0),bb.reshape(-1,2,4,3,3).repeat(2,axis=0).reshape(-1,4,3,3),depth+1))

def pair_gap(A,B,idx,jdx,zones,sections=None):
    # Any separating projection gives a lower bound. Try the midpoint
    # direction and its projection perpendicular to the mean tangent.
    a,b=A[0][idx],B[0][jdx]
    delta=(b[:,0]+b[:,-1]-a[:,0]-a[:,-1])/2
    da,db=a[:,-1]-a[:,0],b[:,-1]-b[:,0]
    v=da/np.linalg.norm(da,axis=1,keepdims=True)+db/np.linalg.norm(db,axis=1,keepdims=True)
    def projection(d):
        normal=d/np.maximum(1.e-15,np.linalg.norm(d,axis=1,keepdims=True))
        return dot(b,normal[:,None]).min(axis=1)-dot(a,normal[:,None]).max(axis=1)
    orthogonal=delta-v*(dot(v,delta)/np.maximum(dot(v,v),1e-15))[:,None]
    # Project also along the shortest vector between the two finite chords.
    # Endpoint-to-segment projections handle nearly parallel chords.
    def to_line(p,l,d):
        t=np.clip(dot(p-l,d)/dot(d,d),0.,1.)
        return l+t[:,None]*d-p
    best=np.maximum(projection(delta),projection(orthogonal))
    for k in (0,-1):
        best=np.maximum(best,projection(to_line(a[:,k],b[:,0],db)))
        best=np.maximum(best,projection(-to_line(b[:,k],a[:,0],da)))
    gap=best-A[1][idx]-B[1][jdx]
    if sections is not None and np.any(gap<=0):
        bad=gap<=0
        order=np.flatnonzero(bad)
        order=order[np.argsort(gap[order])]
        for chunk in np.array_split(order,1+len(order)//64):
            gap[chunk]=refine_contact(sections[0][idx[chunk]],sections[1][jdx[chunk]])
    k=gap.argmin()
    # Excluded spans have axial centre distance >2 mm. Include that bound.
    lower=min(float(gap[k]),2.-A[1].max()-B[1].max())
    require(lower>=0 if sections is not None else lower>0,f'無法確認線芯淨距，保守下界 {lower:.5f} mm')
    return [float(lower)]+[float(min(gap[mask].min(),2.-A[1].max()-B[1].max())) for mask in zones]

def candidates(a,b,distance):
    # An entire span lies inside the coordinate bounds of its controls.
    # Prefix/suffix envelopes preserve overlaps even for non-monotone wires.
    la,ha=a[:,:,1].min(1),a[:,:,1].max(1)
    lb,hb=b[:,:,1].min(1),b[:,:,1].max(1)
    left=np.searchsorted(np.maximum.accumulate(hb),la-distance)
    right=np.searchsorted(np.minimum.accumulate(lb[::-1])[::-1],ha+distance,side='right')
    count=right-left
    i=np.repeat(np.arange(len(a)),count)
    j=np.arange(len(i))+np.repeat(left-np.cumsum(count)+count,count)
    return i,j

def gaps(wires,ends,contact=False):
    boxes={k:(v[0].min((0,1)),v[0].max((0,1)),v[1].max()) for k,v in wires.items()}
    pairs={}
    for a,b in itertools.combinations(wires,2):
        lo,hi,r=boxes[a]
        low,high,r2=boxes[b]
        gap=float(np.linalg.norm(np.maximum(0,np.maximum(lo-high,low-hi)))-r-r2)
        if gap>=.15:
            pairs[a+' / '+b]=gap
            continue
        # Rotate coordinates so candidate intervals use the first lead's exit axis.
        port=ends['AB'.index(a[0])]
        x,y=np.asarray(port['row']),np.asarray(port['exit'])
        R=np.column_stack((x,y,np.cross(x,y)))
        A,B=[(wires[k][0]@R,wires[k][1]) for k in (a,b)]
        distance=2.00001
        if contact:
            # Only report a bound up to the range actually searched.
            distance=min(distance,r+r2+.05)
            axis=int(np.argmax(np.ptp(A[0],axis=(0,1))))
            order=[(axis+1)%3,axis,(axis+2)%3]
            A,B=[(q[...,order],rad) for q,rad in (A,B)]
        i,j=candidates(A[0],B[0],distance)
        # A return leg overlaps the outbound leg in the axial projection.
        # Exclude only pairs proven farther than the existing 2 mm cap
        # by a separating coordinate plane of their Bezier control boxes.
        if len(i)>1600:
            for axis in (0,2,1):
                u,v=A[0][:,:,axis],B[0][:,:,axis]
                keep=(u.min(1)[i]<=v.max(1)[j]+distance)&(v.min(1)[j]<=u.max(1)[i]+distance)
                i,j=i[keep],j[keep]
        pairs[a+' / '+b]=pair_gap(A,B,i,j,[],(wires[a][3],wires[b][3]) if contact else None)[0] if len(i) else float(2.-A[1].max()-B[1].max())
        if contact:pairs[a+' / '+b]=min(pairs[a+' / '+b],distance-r-r2-1.e-9)
    return pairs

def preflight(items,ends,r,contact=False):
    layout=SimpleNamespace(r=r)
    wires={}
    for key,geometry in items.items():
        spans=spans_from_controls(*geometry)
        for _ in range(3):spans=split(spans)
        wires[key]=bounds(spans,layout)+(spans,)
    pairs=gaps(wires,ends,contact)
    pair=min(pairs,key=pairs.get)
    require(pairs[pair]>=(0 if contact else .15),f'{pair} 三維淨距未達 0.15 mm。')
    return pairs[pair]

def limits(p,planes):
    """End fixtures lie entirely behind their contact planes."""
    for origin,inward in planes:
        axial=(p[:,:,0]-origin)@inward
        reach=np.linalg.norm(p[:,:,1:]@inward,axis=-1)
        # Only constrain intervals within reach of the housing bounding sphere.
        local=p[:,:,0]-origin
        dist=np.linalg.norm(np.maximum(0,np.maximum(local.min(1),-local.max(1))),axis=1)
        close=dist<=13.
        require(not close.any() or np.min((axial-reach)[close])>=-2.e-7,'曲面穿入接頭端面，請減少角度或增加端距')


def jacket_separation(core,jacket,cut,normal,name):
    # Each hull is enclosed by its centre controls plus the operator norm
    # of its section vectors. At the common cap use the actual cut plane.
    def bound(p):
        centers=p[:,:,0]
        r=np.linalg.svd(p[:,:,1:],compute_uv=False).max(axis=(1,2))
        z=(centers-cut)@normal
        reach=np.linalg.norm(p[:,:,1:]@normal,axis=-1)
        return centers.min(1),centers.max(1),r,(z-reach).min(1),(z+reach).max(1)
    a,b,r,_,high=bound(core)
    c,d,t,low,_=bound(jacket)
    for start in range(0,len(a),64):
        sl=slice(start,start+64)
        delta=np.maximum(a[sl,None]-d,c-b[sl,None])
        near=np.linalg.norm(np.maximum(delta,0),axis=-1)<=r[sl,None]+t
        require(not (near & ((high[sl,None]>1e-6)|(low<-1e-6))).any(),
                name+' 可能與外被相交，請調整剝口側移或中段必經點。')

def nonlocal_clearance(piece,diameter,name):
    # Local swept sections are protected by the spline curvature bound.
    # For remote spans use conservative centre hulls expanded by the
    # actual section norm. Refine long straight portions as well as arcs.
    for _ in range(10):
        lengths=np.linalg.norm(np.diff(piece[:,:,0],axis=1),axis=2).sum(1)
        large=lengths>diameter*.7
        if not large.any():break
        refined=np.repeat(piece,1+large.astype(int),axis=0)
        refined[np.repeat(large,1+large.astype(int))]=split(piece[large])
        piece=refined
    else:raise ValueError(name+' 自交檢查無法收斂。')
    lo,hi=piece[:,:,0].min(1),piece[:,:,0].max(1)
    r=np.linalg.svd(piece[:,:,1:],compute_uv=False).max(axis=(1,2))
    end=np.cumsum(lengths)
    for i in range(len(piece)):
        first=max(i+1,np.searchsorted(end,end[i]-lengths[i]+3*diameter))
        if first>=len(piece):continue
        delta=np.maximum(lo[first:]-hi[i],lo[i]-hi[first:])
        overlap=np.all(delta<=(r[first:]+r[i])[:,None],axis=1)
        if overlap.any():
            dist=np.linalg.norm(np.maximum(delta[overlap],0),axis=1)
            require((dist>r[first:][overlap]+r[i]).all(),name+' 回程可能自交，請調整折返寬度或中段。')

def fold_check(layout):
    planes=[(np.array(e['center']),np.array(e['exit'])) for e in layout.ends]
    pieces={key:spans_from_controls(*v) for key,v in layout.geometry.items()}
    for piece in pieces.values():limits(piece,planes)
    jacket=pieces.pop('Jacket')
    preflight({key:layout.geometry[key] for key in pieces},layout.ends,layout.r,bool(layout.inputs.get('path_lock')))
    nonlocal_clearance(jacket,2*layout.outer,'外被')
    refined=split(split(jacket))
    for name,core in pieces.items():
        i='AB'.index(name[0])
        turn=layout.turns[i]
        if getattr(turn,'fold',False) or getattr(turn,'nodes',False):nonlocal_clearance(core,2*layout.r,name)
        normal=turn.normal if turn else planes[i][1]
        jacket_separation(split(core),refined,layout.cuts[i],normal,name)
