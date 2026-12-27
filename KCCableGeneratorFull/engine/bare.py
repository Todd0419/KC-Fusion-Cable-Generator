"""Illustrative three-pair lay. No vendor lay data assumed."""
import os,sys
from pathlib import Path
if __name__=='__main__':
    root=Path(__file__).resolve().parent
    sys.path[:0]=[str(root),str(root.parent)]
import numpy as np
import math
from ports import pin,need,CORES,core_keys,validate
from bend import check_fan_spans,normalized
from path_first import Curve,root_run,ROOT_MIN
from clearance import split,gaps,preflight,nonlocal_clearance,limits,bounds
from spline_spans import spans_from_controls
from types import SimpleNamespace

def smooth(x,n):
    if n<=0:return x
    padded=np.pad(x,((n,n),(0,0)),mode='reflect',reflect_type='odd')
    acc=np.vstack([np.zeros((1,3)),np.cumsum(padded,axis=0)])
    return (acc[2*n+1:]-acc[:-2*n-1])/(2*n+1)

def spline(samples,row,r,key,minimum,roots=(),refine=False):
    arc=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(samples,axis=0),axis=1))]
    need(np.diff(arc).min()>1e-7,key+' 局部停滯。')
    tangent=normalized(np.gradient(samples,arc,axis=0,edge_order=2))
    z=normalized(np.cross(row,tangent))
    geo=np.stack([samples,r*np.cross(tangent,z),r*z],axis=1)
    deriv=np.gradient(geo,arc,axis=0,edge_order=2)
    for skip in ((32,16,8) if refine else (100,60,32,16,8)):
        idx=np.linspace(0,len(arc)-1,int(len(arc)/skip)+2).round().astype(int)
        knots=arc[idx]
        x,d=geo[idx],deriv[idx]
        for end,axis in roots:
            # Replace the complete first millimetre with an exact axial cubic.
            station=ROOT_MIN if end==0 else arc[-1]-ROOT_MIN
            keep=knots>station+.04 if end==0 else knots<station-.04
            cap=geo[end].copy()
            cap[0]=samples[end]
            block=np.stack([cap,cap])
            block[1,0]+=axis*ROOT_MIN
            slope=np.zeros_like(block)
            slope[:,0]=axis if end==0 else -axis
            if end==0:
                knots=np.r_[0.,station,knots[keep]]
                x,d=np.concatenate([block,x[keep]]),np.concatenate([slope,d[keep]])
            else:
                knots=np.r_[knots[keep],station,arc[-1]]
                x,d=np.concatenate([x[keep],block[::-1]]),np.concatenate([d[keep],slope])
        h=np.diff(knots)[:,None,None]/3
        hand=np.stack([x[:-1]+d[:-1]*h,x[1:]-d[1:]*h],axis=1)
        ctrl=np.concatenate([x[:1],hand.reshape(-1,3,3),x[-1:]])
        spans=spans_from_controls(knots,ctrl)
        i=np.searchsorted(knots[1:-1],arc)
        t=(arc-knots[i])/(knots[i+1]-knots[i])
        basis=np.stack([(1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3],axis=1)
        fit=np.einsum('nk,nkij->nij',basis,spans[i])
        if np.max(np.linalg.norm(geo-fit,axis=2).sum(1))<.008:
            # Match the section envelope used by clearance.bounds before accepting a fit.
            if np.linalg.svd(spans[:,:,1:],compute_uv=False)[...,0].max()+1.e-6 < r+.001:
                if refine and skip>8:
                    try:check_fan_spans((knots,ctrl),minimum,key)
                    except ValueError:continue
                break
    else:raise ValueError(key+' 對絞擬合未達精度。')
    check_fan_spans((knots,ctrl),minimum,key)
    nonlocal_clearance(spans,r*2,key)
    length=bounds(spans,SimpleNamespace(r=r))[2]
    return (knots,ctrl),dict(length=length,path=fit[np.linspace(0,len(fit)-1,193).round().astype(int),0].tolist())

def local_return(geometry,detail,key,r,minimum,limit,angle,sign,port):
    """Replace only straight spans before untwist ends. Angle is explicitly requested."""
    knots,ctrl=geometry
    spans=spans_from_controls(knots,ctrl)
    lo=int(np.searchsorted(knots,3.5))
    hi=int(np.searchsorted(knots,limit-1.6))-1
    need(hi>lo+1,key+' 解絞直段太短。')
    origin=spans[lo,0,0]
    target=spans[hi,0,0]
    axial=np.array(port['exit'])
    width=(target-origin)@axial
    need(np.linalg.norm(target-origin-width*axial)<1e-7 and width>0,key+' 局部段非直線。')
    row=np.array(port['row'])
    side=sign*np.cross(row,axial)
    toward=-np.sign((origin-port['center'])@row)
    side=normalized(side+.18*toward*row)
    # Four equal quarters with smooth transitions in curvature at the joins.
    u=np.linspace(0,1,4097)
    x=np.minimum(u,1-u)/.08
    rise=np.where(x<1,(1-np.cos(math.pi*x))/2,1.)
    ramp=np.r_[0.,np.cumsum((rise[1:]+rise[:-1])*.5)]
    ramp/=ramp[-1]
    theta=math.radians(angle)*np.r_[ramp,ramp[-2::-1],-ramp[1:],-ramp[-2::-1]]
    tangent=np.cos(theta)[:,None]*axial+np.sin(theta)[:,None]*side
    step=.5*(tangent[1:]+tangent[:-1])
    need(step.sum(0)@axial>0,key+' 回彎角度不適用。')
    ds=width/(step.sum(0)@axial)
    c=np.vstack([origin,origin+ds*np.cumsum(step,axis=0)])
    c[-1]=target
    # Rotation in the bend plane preserves the two section vectors.
    def rotate(vec):
        radial=-np.sin(theta)[:,None]*axial+np.cos(theta)[:,None]*side
        return vec+(vec@side)*(radial-side)+(vec@axial)*(tangent-axial)
    a,b=spans[lo,0,1:]
    profile=np.stack([c,rotate(a),rotate(b)],axis=1)
    deriv=np.gradient(profile,ds,axis=0)
    deriv[:,0]=tangent
    deriv[[0,-1],1:]=0.
    idx=np.arange(0,len(theta),128)
    dt=ds*128
    points=profile[idx];d=deriv[idx]*(dt/3)
    handles=np.stack([points[:-1]+d[:-1],points[1:]-d[1:]],axis=1).reshape(-1,3,3)
    n=knots[lo]+np.arange(len(idx))*dt
    k=np.r_[knots[:lo],n,knots[hi+1:]-knots[hi]+n[-1]]
    control=np.concatenate([ctrl[:1+2*lo],handles,ctrl[1+2*hi:]])
    check_fan_spans((k,control),minimum,key)
    fitted=spans_from_controls(k,control)
    need(np.allclose(fitted[:lo],spans[:lo],rtol=0,atol=1e-8) and
         np.allclose(fitted[lo+len(idx)-1:],spans[hi:],rtol=0,atol=1e-8),'局部回彎改變了保留段。')
    nonlocal_clearance(fitted,2*r,key)
    length=bounds(fitted,SimpleNamespace(r=r))[2]
    free_length=detail['free_length']+length-detail['length']
    t=np.linspace(0,1,4,endpoint=False)
    basis=np.stack([(1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3],axis=1)
    path=np.vstack([(basis@fitted[:,:,0]).reshape(-1,3),fitted[-1,-1,0]])
    return (k,control),dict(detail,path=path.tolist(),length=length,free_length=free_length,extra=length-detail['length'])

def strands(job,side=None,curve=None):
    cfg,ends=job['cfg'],job['ends']
    if curve is None:curve=Curve(cfg['path_lock'])
    L=curve.length if side is None else cfg[side.lower()]
    r=cfg.get('wire',.70)/2
    from ports import core_limit
    minimum=max(r*1.2,.5) if side is None and cfg.get('compact_illustration') else core_limit(cfg)
    if side and 'layout_r' in cfg:minimum=cfg['layout_r']
    need(L>=14,'全散線需要更長的兩端解絞區。')
    grid=np.linspace(0,L,math.ceil(L*100)+1)
    p,v=curve.at(curve.length-grid if side=='B' else grid)
    if side=='B':v=-v
    normal=np.linalg.svd(v,full_matrices=False)[2][-1]
    nonplanar=abs(v@normal).max()>=1e-6
    def phi(e,t):
        return math.atan2(normal@e['row'],np.cross(normal,t)@e['row'])
    maps=[cfg['map_'+k] for k in 'ab']
    offsets=[np.array([(np.array(pin(e,n))-e['center'])@e['row'] for n in pins]) for e,pins in zip(ends,maps)]
    j=1 if side=='B' else 0
    a=phi(ends[j],v[0])
    flat=bool(side and side==cfg.get('flat_end'))
    if flat:
        from path_first import flat_frame
        u0,v0,w0=flat_frame(curve,side,ends[0 if side=='A' else 1])
        stop_arc=float(curve.start[4] if side=='A' else curve.length-curve.start[-5])
        need(L>=20,'水平試畫請留至少 20 mm 露芯供彎後收攏。')
    else:need(root_run(curve,side or 'A')>=ROOT_MIN-1.e-7,'第一彎前需保留孔後 1 mm。')
    twist=0.
    reverse=False
    if side is None:
        b=phi(ends[1],v[-1])
        da,db=(np.diff(row) for row in offsets)
        need((np.all(da>0) or np.all(da<0)) and (np.all(db>0) or np.all(db<0)),
             'A/B 孔位須各自依同一方向排列（可整排反向）；任意交叉配線尚未支援。')
        reverse=da[0]*db[0]<0
        if reverse:b+=math.pi
        twist=(b-a+math.pi)%(2*math.pi)-math.pi
        need(root_run(curve,'B')>=ROOT_MIN-1.e-7,'B 孔後直段不足 1 mm。')
    def ramp(u):
        u=np.clip(u,0.,1.)
        return u**3*(10+u*(-15+6*u))
    phase=(a+twist*ramp((grid-4)/(L-8)))[:,None]
    row=np.cross(normal,v)*np.cos(phase)+normal*np.sin(phase)
    if nonplanar:
        # Minimum rotation between adjacent unit tangents, seeded at the pin row.
        basis=np.eye(3)[np.argmin(abs(v),axis=1)]
        x=normalized(np.cross(v,basis))
        y=np.cross(v,x)
        k=np.cross(v[:-1],v[1:])
        denom=1.+np.sum(v[:-1]*v[1:],axis=1)
        need(denom.min()>1.e-6,'局部切線反向。')
        d=np.cross(k,x[:-1])
        moved=x[:-1]+d+np.cross(k,d)/denom[:,None]
        delta=np.arctan2(np.sum(moved*y[1:],axis=1),np.sum(moved*x[1:],axis=1))
        initial=np.asarray(ends[j]['row'])
        angle=math.atan2(initial@y[0],initial@x[0])+np.r_[0.,np.cumsum(delta)]
        if side is None:
            final=np.asarray(ends[1]['row'])*(-1 if reverse else 1)
            target=math.atan2(final@y[-1],final@x[-1])
            roll=(target-angle[-1]+math.pi)%(2*math.pi)-math.pi
            angle+=roll*ramp((grid-4)/(L-8))
        row=x*np.cos(angle[:,None])+y*np.sin(angle[:,None])
    across=np.cross(row,v)
    geometry={};details=[]
    # Three separate pair axes. Ease angular speed to zero at each cap.
    start=cfg.get('fan_free',{}).get(side,4.5)
    if start!=4.5:
        need(side in ('A','B') and 4.5<=start<=L-16,'請留足解絞後的收束與對絞長度。')
        need(np.linalg.norm(p[0]+start*v[0]-curve.at([start if side=='A' else curve.length-start])[0][0])<1e-6,'解絞測試段須沿接頭軸。')
    short=side and L<20 and side not in cfg.get('fan_free',{})
    if short:start=1.8
    stop=L-(4.5 if side is None else (1. if short else 2.))
    if side and side not in cfg.get('fan_free',{}) and np.min(v@v[0])<-.96:
        # Carry the open pin row around a return before forming the cut pattern.
        back=grid[np.flatnonzero(v@v[0]<-.96)[0]]
        start=max(start,min(float(back)+4.,stop-17.))
    if side and side not in cfg.get('fan_free',{}):
        # Prefer completing the local return before gathering when a full blend fits.
        turns=[s[-1] if side=='A' else curve.length-s[0] for label,s,cur in zip(curve.labels,curve.arc,curve.peak)
               if label.startswith(side+' 端 ') and cur.max()>1e-6]
        if turns and max(turns)+17.<=stop and np.min(v@v[0])<-.96:
            start=max(start,float(max(turns)))
    keep_row=False
    if side and cfg.get('kc_sample') and side not in cfg.get('fan_free',{}):
        # Keep a single row around tight early turns if the full blending run still fits.
        for stations,curvature in zip(curve.arc,curve.peak):
            last=stations[-1] if side=='A' else curve.length-stations[0]
            if curvature.max()>.4 and last+17.<=stop and last>start:start=float(last);keep_row=True
    rate=ramp((grid-start)/5)*ramp((stop-grid)/5)
    integral=np.cumsum(rate)
    amount=integral/integral[-1]
    turns=max(1,round((stop-start-5)/32)) if side is None else (stop-start-5)/32
    theta=amount*(turns*2*math.pi)
    blend=ramp((grid-start)/min(17.,stop-start))
    if side is None:
        blend=ramp((np.minimum(grid,L-grid)-start)/min(17.,(stop-start)/2))
    close=ramp(((grid if side else np.minimum(grid,L-grid))-start)/min(10.,(stop-start) if side else (stop-start)/2))
    radius=.625-(.625-(r+(.006 if side else .014)))*close

    keys=core_keys(cfg)
    five=len(keys)==10
    if five:
        # Ordered pair centres; the spare pair is not exposed past the cuts.
        centers=np.stack((np.cos(np.arange(5)*2*math.pi/5+.38),np.sin(np.arange(5)*2*math.pi/5+.38)),axis=1)*1.55
        centers=centers[np.argsort(centers[:,0])]
    for i,name in enumerate(keys):
        pair=offsets[j][2*(i//2):2*(i//2)+2]
        center=pair.mean()
        end_radius=abs(pair[1]-pair[0])/2
        sign=np.sign(offsets[j][i]-center)
        if side:
            need(abs(2*end_radius-1.25)<1e-6,'此對絞試作只支援每對兩個相鄰孔位。')
            rr=radius
        else:
            other=offsets[1][2*(i//2):2*(i//2)+2]*(-1 if reverse else 1)
            # Endpoint pitch can differ; blend only into the paired bundle.
            # Match B's actual row after transporting the frame along the route.
            mix=ramp(grid/L)
            center=center*(1-mix)+other.mean()*mix
            end_radius=end_radius*(1-mix)+abs(other[1]-other[0])*mix/2
            rr=end_radius*(1-close)+(r+.014)*close
        span=(4*r+(.048 if side else .090))/math.sqrt(3.)
        x=center*(1-blend)+np.sign(offsets[j][-1]-offsets[j][0])*(i//2-1)*span*math.sqrt(.75)*blend+sign*rr*np.cos(theta)
        y=(span if i//2==1 else -.5*span)*blend+sign*rr*np.sin(theta)
        if five:
            dest=centers[i//2]
            x=center*(1-blend)+np.sign(offsets[j][-1]-offsets[j][0])*dest[0]*blend+sign*rr*np.cos(theta)
            y=dest[1]*blend+sign*rr*np.sin(theta)
        coords=p+row*x[:,None]+across*y[:,None]
        filtered=smooth(smooth(coords,60),60)
        edge=ramp((grid-3)/1.25)*ramp((L-grid-.45)/1.5)
        if keep_row:
            filtered=smooth(smooth(coords,12),12)
            edge=ramp((grid-ROOT_MIN)/.55)*ramp((L-grid-.45)/1.5)
        coords=coords+edge[:,None]*(filtered-coords)
        key=(side or 'A')+'.'+name
        roots=[(0,np.asarray(ends[j]['exit']))]
        if not side:roots.append((-1,np.asarray(ends[1]['exit'])))
        try:
            if flat:
                idx=np.searchsorted(grid,stop_arc+.02)
                base=pin(ends[j],maps[j][i])
                start_line=np.asarray(base)+1.65*(u0+v0)
                after=np.vstack([start_line,coords[idx:]])
                straight=grid[idx:]<=stop_arc+1.4
                after[1:][straight]=start_line+(grid[idx:][straight]-stop_arc)[:,None]*v0
                post_row=np.vstack([w0,row[idx:]])
                post_row[1:][straight]=w0
                (kn,ct),detail=spline(after,post_row,r,key,minimum,[(0,v0)],keep_row)
                from path_first import elbow
                # Double knots use two handles per span. Match derivative scale at the join.
                ang=np.linspace(0,math.pi/2,17)[:,None]
                centers=base+1.65*(np.sin(ang)*u0+(1-np.cos(ang))*v0)
                dt=4*1.65*math.tan(math.pi/128)
                vec=dt/3*(np.cos(ang)*u0+np.sin(ang)*v0)
                ar=np.stack([centers[:-1],centers[:-1]+vec[:-1],centers[1:]-vec[1:],centers[1:]],axis=1)
                pole=np.vstack([ar[0,0],ar[:,1:3].reshape(-1,3),ar[-1,-1]])
                radial=(pole-base)/1.65-v0
                sign=np.cross(w0,u0)@v0
                arc_ctrl=np.stack([pole,np.tile(w0*r,(len(pole),1)),-sign*r*radial],axis=1)
                need(np.max(abs(arc_ctrl[-1]-ct[0]))<1e-6,key+' 水平接縫不連續。')
                knots=np.arange(17)*dt
                check_fan_spans((knots,arc_ctrl),1.64,key+' 水平局部')
                ctrl=np.concatenate((arc_ctrl[:-1],ct[1:]))
                geo=(np.r_[knots[:-1],kn+knots[-1]],ctrl)
                full=spans_from_controls(*geo)
                check_fan_spans((geo[0][:17],np.vstack([ctrl[:33],full[15,3][None,:,:]])),1.64,key)
                check_fan_spans((geo[0][16:],np.concatenate([full[16,:1],ctrl[33:]])),minimum,key)
                nonlocal_clearance(full,2*r,key)
                height=(ctrl[:35,0]-base)@u0+np.linalg.norm(ctrl[:35,1:]@u0,axis=1)
                need(height.max()<=2.+1e-7 and abs(height.max()-2.)<1e-6,key+' 超過 2 mm 外包。')
                need(np.linalg.norm(normalized((pole[1]-pole[0])[None,:])[0]-u0)<1e-7,key+' 出口方向錯誤。')
                detail['length']=bounds(full,SimpleNamespace(r=r))[2]
                detail['path']=(p[grid<stop_arc]+np.asarray(base)-ends[j]['center'])[::8].tolist()+detail['path']
                roots=[]
            else:geo,detail=spline(coords,row,r,key,minimum,roots,keep_row)
        except ValueError as exc:
            speeds=np.gradient(coords,grid,axis=0)
            rate=np.linalg.norm(np.cross(speeds,np.gradient(speeds,grid,axis=0)),axis=1)/np.maximum(np.linalg.norm(speeds,axis=1)**3,1e-12)
            station=grid[np.argmax(rate)]
            label=curve.labels[np.searchsorted(curve.start[1:-1],curve.length-station if side=='B' else station)]
            from bend import CoreRadiusError
            if isinstance(exc,CoreRadiusError):
                s=float(station if side!='B' else curve.length-station)
                e=CoreRadiusError(f'{exc} 取樣最緊處接近{label}，距 {side or "A"} 端約 {station:.2f} mm。')
                e.location=dict(kind='core',side=side,key=key,at=s,
                                index=int(np.searchsorted(curve.start[1:-1],s)),
                                point=coords[np.argmax(rate)].tolist(),label=label,limit=minimum,
                                radius=float(1/rate.max()) if rate.max()>1.e-10 else None)
                e.route_issue=dict(kind='core',segment=label,index=e.location['index'],
                                   station_mm=s,point=e.location['point'],
                                   required_mm=minimum,side=side,key=key,
                                   pin=int(maps[j][i]))
                raise e from exc
            raise ValueError(f'{exc} 取樣最緊處接近{label}。') from exc
        for end in ([j] if side else [0,1]):
            index=0 if end==j else -1
            need(np.linalg.norm(coords[index]-pin(ends[end],maps[end][i]))<1.e-6,'對絞芯線沒有接到指定孔位。')
        if side:
            # Conservative upper bound through the first complete fitted span
            # beyond the nominal onset of pair rotation. Includes root straight.
            spans=spans_from_controls(*geo)[:,:,0]
            s=np.linalg.norm(np.diff(coords,axis=0),axis=1).cumsum()
            end=np.searchsorted(geo[0],s[np.searchsorted(grid,start)-1])+1
            detail['free_length']=float(np.linalg.norm(np.diff(spans[:end],axis=1),axis=2).sum())
        local=cfg.get('fan_return',{})
        if side and key in local:
            angle=local[key]
            need(0<abs(angle)<=110,key+' 指定角度需在 ±110° 內。')
            if 'free_max' in cfg:need(start<=cfg['free_max'],key+' 超過最大解絞設定。')
            geo,detail=local_return(geo,detail,key,r,minimum,start,abs(angle),np.sign(angle),ends[j])
        spans=spans_from_controls(*geo)[:,:,0]
        for end,axis in roots:
            line=spans[0] if end==0 else spans[-1,::-1]
            need(np.max(np.linalg.norm(line-line[0]-np.linspace(0,1,4)[:,None]*axis,axis=1))<1.e-6,key+' 根部 1 mm 直出未確認。')
        geometry[key]=geo
        details.append(dict(detail,pin=maps[j][i],turns=turns))
    if side and 'free_max' in cfg:
        for key,d in zip(geometry,details):
            need(d['free_length']<=cfg['free_max'],f"{key} 解絞保守上界 {d['free_length']:.3f} mm，未確認符合最大解絞。")
    if side and 'length_spread' in cfg:
        lengths=[d['length'] for d in details]
        need(max(lengths)-min(lengths)<=cfg['length_spread'],side+' 端逐芯露芯長差超過設定。')
    return geometry,details

def sleeve(job,sections):
    cfg=job['cfg']
    if 'sleeve' not in cfg:return None
    a,b,inside,outside=cfg['sleeve']
    curve=Curve(cfg['path_lock'])
    need(1<a<b<curve.length-1 and b-a>=1 and 0<inside<outside and all(math.isfinite(q) for q in (a,b,inside,outside)),
         '熱縮示意需留兩端散線、長度至少 1 mm、外徑大於內徑。')
    points,v=curve.at([a,b])
    axis=points[1]-points[0]
    need(abs(np.linalg.norm(axis)-(b-a))<1.e-6,'熱縮示意限同一直段，請移動套管區間。')
    axis/=np.linalg.norm(axis)
    for port in job['ends']:
        delta=np.clip((np.asarray(port['center'])-points[0])@axis,0,b-a)
        need(np.linalg.norm(port['center']-points[0]-delta*axis)>outside/2,'熱縮示意過近接頭。')
    high=0.
    for name,sp in sections.items():
        center=sp[:,:,0]-points[0]
        along=center@axis
        reach=np.linalg.norm(sp[:,:,1:]@axis,axis=-1)
        hit=((along+reach).max(1)>=-1.e-6)&((along-reach).min(1)<=b-a+1.e-6)
        need(hit.any(),name+' 未穿過熱縮區間。')
        radial=np.linalg.norm(center-along[:,:,None]*axis,axis=-1)
        bound=radial+np.linalg.svd(sp[:,:,1:],compute_uv=False)[...,0]
        high=max(high,float(bound[hit].max()))
        need(high+1.e-6<=inside/2,f'{name} 熱縮內徑不足或未確認，包絡需至少 {math.ceil(2000*high)/1000:.3f} mm。')
    u=np.eye(3)[np.argmin(abs(axis))]
    u=normalized(np.cross(axis,u)[None])[0]
    w=np.cross(axis,u)
    ring=np.array([u*math.cos(t)+w*math.sin(t) for t in np.linspace(0,2*math.pi,33)])*outside/2
    lines=[(q+ring).tolist() for q in points]+[(points+d).tolist() for d in ring[:-1:8]]
    return dict(origin=points[0].tolist(),axis=axis.tolist(),length=b-a,inner=inside,outer=outside,lines=lines)

def make_sleeve(info):
    from OCP.gp import gp_Ax2,gp_Pnt,gp_Dir
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from backend import good
    loc=gp_Ax2(gp_Pnt(*info['origin']),gp_Dir(*info['axis']))
    outer,inner=[BRepPrimAPI_MakeCylinder(loc,info[k]/2,info['length']).Shape() for k in ('outer','inner')]
    body=BRepAlgoAPI_Cut(outer,inner).Shape()
    good(body,1)
    return body

def check_sleeve(body,info):
    from backend import parts,TopAbs_FACE,TopoDS,BRepAdaptor_Surface,good
    from OCP.GeomAbs import GeomAbs_Cylinder,GeomAbs_Plane
    good(body,1)
    radii=[];caps=[]
    axis=np.asarray(info['axis'])
    for face in parts(body,TopAbs_FACE):
        s=BRepAdaptor_Surface(TopoDS.Face_s(face))
        if s.GetType()==GeomAbs_Cylinder:
            c=s.Cylinder()
            radii.append(2*c.Radius())
            need(np.linalg.norm(np.cross(np.subtract(c.Location().Coord(),info['origin']),axis))<1.e-7 and
                 np.linalg.norm(np.cross(c.Axis().Direction().Coord(),axis))<1.e-8,'熱縮軸線回讀錯誤。')
        elif s.GetType()==GeomAbs_Plane:
            need(np.linalg.norm(np.cross(s.Plane().Axis().Direction().Coord(),axis))<1.e-8,'熱縮端面回讀錯誤。')
            caps.append(np.subtract(s.Plane().Location().Coord(),info['origin'])@axis)
        else:raise ValueError('熱縮出現額外曲面。')
    need(len(caps)==len(radii)==2 and np.allclose(sorted(caps),[0,info['length']],atol=1.e-7,rtol=0) and
         np.allclose(sorted(radii),[info['inner'],info['outer']],atol=1.e-7,rtol=0),'熱縮尺寸回讀錯誤。')

def bare(job):
    cfg,ends=job['cfg'],job['ends']
    validate(cfg,ends)
    geometry,details=strands(job)
    planes=[(np.array(e['center']),np.array(e['exit'])) for e in ends]
    for g in geometry.values():limits(spans_from_controls(*g),planes)
    gap=preflight(geometry,ends,cfg.get('wire',.7)/2,True)
    extra={}
    if 'sleeve' in cfg:extra['sleeve']=sleeve(job,{k:split(split(spans_from_controls(*g))) for k,g in geometry.items()})
    return dict(**extra,paths=[x['path'] for x in details],lengths=[x['length'] for x in details],gap=gap,jacket=0.,compact=bool(cfg.get('compact_illustration'))),geometry

def illustration(job,path):
    from worker import cad,contacts,checks,parts,TopAbs_FACE,TopoDS
    from backend import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_BSplineSurface
    data,geo=bare(job)
    palette=ports.core_colors(job['cfg'])
    products=[(key,color,cad.tube(*g)) for (key,g),color in zip(geo.items(),palette)]
    if 'sleeve' in data:products.append(('Sleeve','黑',make_sleeve(data['sleeve'])))
    cad.write_parts(products,str(path))
    objects=contacts.named_solids(path,len(products))
    if 'sleeve' in data:check_sleeve(objects.pop('Sleeve'),data['sleeve'])
    need(set(objects)==set(geo),'全散線回讀識別失敗。')
    recovered={}
    for key,solid in objects.items():
        surfaces=[BRepAdaptor_Surface(TopoDS.Face_s(f)) for f in parts(solid,TopAbs_FACE)]
        tubes=[sf.BSpline() for sf in surfaces if sf.GetType()==GeomAbs_BSplineSurface]
        need(len(tubes)==1 and len(surfaces)==3,key+' 回讀管面錯誤。')
        spans=checks.recover(tubes[0],*geo[key])
        for _ in range(3):spans=split(spans)
        recovered[key]=bounds(spans,SimpleNamespace(r=job['cfg'].get('wire',.7)/2))+(spans,)
    need(min(gaps(recovered,job['ends'],True).values())>=0,'STEP 芯間距未確認。')
    if 'sleeve' in data:sleeve(job,{k:v[3] for k,v in recovered.items()})
    return data

if __name__=='__main__':
    import json,sys
    from pathlib import Path
    folder=Path(sys.argv[1])
    report=illustration(json.loads((folder/'job.json').read_text(encoding='utf8')),folder/'BareDemo.step')
    (folder/'result.json').write_text(json.dumps(report,allow_nan=False),encoding='utf8')
