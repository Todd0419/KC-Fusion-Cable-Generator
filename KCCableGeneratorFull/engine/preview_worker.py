"""Line-only local calculator. No OCCT, STEP, files or Fusion model edits."""
import sys,os,json,math
import numpy as np
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here),str(here.parent)]
from bend import Route, tail_details, preflight_fan, FanRejected
from routing import Guide
import ports

def candidates(g):
    # Without an explicit axis, the straight segment defines the cut tangent.
    yield g
    l,u,s=g['cut']
    movable=bool(g.get('direction')) or (l==s==0 and u>g['straight'])
    # Finite fallback, entered only after the original failed. No U threshold.
    for pin in (3.,2.,1.5,1.25):
        if u<=pin+1.25:continue
        if movable or pin==3:
            starts=((4.,7.,10.) if pin==3 else (pin,)) if movable else (g['straight'],)
            for straight in starts:
                if straight+1.25>=u:continue
                for gather in (10.,9.,12.,8.5,14.):
                    if gather+2.25>math.dist([0,straight,0],g['cut']):continue
                    trial=dict(g,straight=straight,pin_straight=pin,gather=gather)
                    if trial!=g:yield trial
                if straight>=pin+4:
                    trial=dict(g,straight=straight,pin_straight=pin)
                    trial.pop('gather',None)
                    if trial!=g:yield trial
        # Blended pin paths retain the reference for cut_frame, even when
        # moving the physical start of the turn closer to the connector.
        if math.hypot(l,s)>1 and u>g['straight']:
            for shape in (1,4,3,5):
                trial=dict(g,pin_straight=pin,fan=shape)
                trial.pop('gather',None)
                yield trial

    # Existing successful solutions always win. Add at most 16 fallbacks.
    if math.hypot(l,s)>1 and u>g['straight'] and not g.get('via'):
        for pin in (3.,2.,1.5,1.25):
            if u<=pin+1.25:continue
            for shape in (7,9,10,8):
                trial=dict(g,pin_straight=pin,fan=shape)
                trial.pop('gather',None)
                yield trial

    # Last resort only. Keep the cut and use the original tangent reference.
    if not g.get('via') and u>g['straight']:
        axial=not (l or s or g.get('aim')) and g.get('direction') in (None,'U+')
        for pin in (3.,2.,1.5,1.25):
            if u<=pin+1.25:continue
            for shape in ((11,) if axial else (11,12,13,14,15,16,17,18,19)):
                trial=dict(g,pin_straight=pin,fan=shape)
                trial.pop('gather',None)
                yield trial

def staged_tail(req):
    if not req.get('auto_tail') or req['cfg']['guide'].get('fold'):return evaluate(req)
    cfg=req['cfg']
    best=None
    error=None
    rejected=None
    for g in candidates(cfg['guide']):
        try:
            tail=evaluate(dict(req,cfg=dict(cfg,guide=g)))
        except FanRejected as exc:
            if rejected is None:rejected=exc
            continue
        except ValueError as exc:
            if error is None:error=exc
            continue
        radius=min((c['radius'] for c in tail['cores'] if c['radius'] is not None),default=math.inf)
        tail['chosen']=g
        if radius>=cfg['flex']:
            # An axial gather can pass sampling but overshoot in the fitted spline.
            if g.get('gather') and not g['cut'][0] and not g['cut'][2] and not g.get('aim') and g.get('direction') in (None,'U+'):
                from bend import lead,check_fan_spans
                try:
                    t=Guide(req['port'],g,req['side'].upper())
                    for idx,num in enumerate(sorted(cfg['pins'])):
                        geom=lead(req['port'],num,idx,t.length,cfg['wire']/2,t)
                        check_fan_spans(geom,cfg['flex'],f'第 {num} 孔')
                except ValueError as exc:
                    if rejected is None:rejected=exc
                    continue
            return tail
        if best is None or radius>best[0]:best=(radius,tail)
    if rejected:
        raise FanRejected('目前試算未找到可通過實體檢查的路徑。'+str(rejected))
    if best:return best[1]
    raise ValueError('目前試算未找到符合條件的路徑，請移遠剝口或調朝向。'+str(error))

def evaluate(req):
    side,port,cfg=req['side'],req['port'],req['cfg']
    guide=cfg['guide']
    # Reuse unchanged production validations without needing a second connector.
    base=dict(a=28,b=32,total=0,bow=0,map_a=cfg['pins'],map_b=cfg['pins'],
              wire=cfg['wire'],flex=cfg['flex'],lead_guides={side:guide})
    ports.validate(base,[port,port])
    turn=Guide(port,guide,side.upper()+' 端')
    d=tail_details(port,cfg['pins'],turn.length,cfg['wire']/2,turn,turn.cut)
    if turn.fold:
        narrow=min(turn.radius-(np.asarray(ports.pin(port,pin))-turn.center)@turn.side for pin in cfg['pins'])
        if narrow<cfg['flex']:
            raise ValueError(f"折返太窄，內圈 R {narrow:.2f} mm，請將 L／S 合成寬度增至至少 {2*(turn.radius+cfg['flex']-narrow):.2f} mm。")
        d['blended']=turn.blended
        preflight_fan(port,cfg['pins'],turn,cfg['wire']/2,cfg['flex'],side)
    if turn.nodes and all(c['radius'] is None or c['radius']>=cfg['flex'] for c in d['cores']):preflight_fan(port,cfg['pins'],turn,cfg['wire']/2,cfg['flex'],side)
    if turn.fan:
        d['fan']=turn.fan
        # Cheap rejection first. Never approve a fan on samples alone.
        if all(c['radius'] is None or c['radius']>=cfg['flex'] for c in d['cores']):
            preflight_fan(port,cfg['pins'],turn,cfg['wire']/2,cfg['flex'],side)
    d['tangent']=turn.normal.tolist()
    return d


def main():
    for line in sys.stdin:
        try:
            req=json.loads(line)
            if req.get('side')=='end_local':
                from end_local import compose
                print(json.dumps(compose(req),allow_nan=False),flush=True)
                continue
            if req.get('side')=='fixedTail51':
                from smooth_tail47 import fixed_tail
                print(json.dumps(fixed_tail(req),allow_nan=False),flush=True)
                continue
            if req.get('side')=='tailSmooth47':
                from smooth_tail47 import fit
                print(json.dumps(fit(req),allow_nan=False),flush=True)
                continue
            if req.get('side')=='tailR46':
                from path_first import Curve
                c=Curve(req['parts'])
                peak=max(float(k.max()) for k in c.peak)
                print(json.dumps(dict(radius=1/peak if peak>1e-10 else None),allow_nan=False),flush=True)
                continue
            if req.get('side')=='tails42':
                from path_first import Curve,strips,root_run
                parts=req['parts']
                c=Curve(parts)
                if not req.get('draft'):c.check(0,c.length,1.85 if req['static'] else req['flex'])
                data=dict(parts=parts,roots=[root_run(c,k) for k in 'AB'],compact=False,length=c.length,
                          path=c.at(np.linspace(0,c.length,257))[0].tolist(),pairs=strips(parts,7.05 if req['static'] else req['jacket']))
                data['route_material']=req.get('route_material')
                print(json.dumps(data,allow_nan=False),flush=True)
                continue
            if req.get('side')=='seamGuard56':
                from seam_guard56 import request
                print(json.dumps(dict(issue=request(req['job'],req['after'])),allow_nan=False),flush=True)
                continue
            if req.get('side')=='seam50':
                from seam50 import refit,suggest
                if 'locked' in req and 'job' in req:
                    from repair_draft import repair
                    cap=3. if req.get('extend',True) else 0.
                    answer=None
                    if req.get('iteration_trial'):
                        try:
                            from route_opt_v1 import try_refit
                            from tail_protection import TailProtection
                            answer=TailProtection(req['job']).filter_options(
                                try_refit(req['job'],req['locked'],cap))
                        except (ImportError,ValueError,OSError):
                            pass
                    if answer is None:
                        answer=repair(req['job'],req['locked'],max_extra=cap)
                else:
                    answer=suggest(req) if 'job' in req else refit(req)
                    if 'job' in req:
                        from tail_protection import TailProtection
                        answer=TailProtection(req['job']).filter_options(answer)
                        if answer is None:raise ValueError('候選改變已驗收散線，保留原路徑。')
                if req.get('iteration_trial'):
                    from deviation_guard import certify
                    matched=[]
                    for o in answer['options']:
                        if o.get('partial') or not o.get('jacket_ok'):continue
                        drift=certify(req['job']['cfg']['path_lock'],o['parts'],.5)
                        if drift is not None:matched.append(dict(o,drift=drift,shift=drift['bound_mm']))
                    if not matched:raise ValueError('沒有能確認在 0.5 mm 內的合格候選。原路徑未變更。')
                    answer['options']=matched
                print(json.dumps(answer,allow_nan=False),flush=True)
                continue
            if req.get('side')=='routeDrift39':
                from deviation_guard import certify
                drift=certify(req['before'],req['after'],.5)
                print(json.dumps(dict(drift=drift),allow_nan=False),flush=True)
                continue
            if req.get('side')=='stations':
                from path_first import stations
                print(json.dumps(stations(req),allow_nan=False),flush=True)
                continue
            if req.get('side')=='skeleton':
                from path_first import compile_path
                from path_first import strips
                if req.get('static_fit'):
                    ports.need(req.get('kc_sample') is True and req.get('layout_cap') is None and
                         not req.get('flat_end') and req.get('flex')==6 and req.get('jacket_r')==10 and
                         req.get('draft_points') is not None,
                         '實測靜態不能混用自訂 R、特殊水平端或舊版分段。')
                    # Permit an editable skeleton before strip boundaries are known.
                    # Window/STEP checks the actual core curves and jacket window separately.
                    from ports import jacket_limit
                    try:
                        data=compile_path(req['arms'],1.85,draft_points=req['draft_points'])
                    except ValueError:
                        data=compile_path(req['arms'],1.85,draft_points=req['draft_points'],continuous_u=True)
                    data['pairs']=strips(data['parts'],jacket_limit(dict(fit5=True,
                        kc_sample='KC-28-3P-static-v1',layout_r=1.85,cable_type='28-3P',
                        od=4.10,min_r=10,path_lock=data['parts'])))
                    print(json.dumps(data,allow_nan=False),flush=True)
                    continue
                if req.get('layout_cap') is not None:
                    data=compile_path(req['arms'],.5,draft_points=req['draft_points'],layout_cap=req['layout_cap'],sample=req.get('kc_sample',False),flat=req.get('flat_end'))
                    data['pairs']=[]
                    print(json.dumps(data,allow_nan=False),flush=True)
                    continue
                try:data=compile_path(req['arms'],req['flex'],draft_points=req.get('draft_points'))
                except ValueError as exc:
                    try:data=compile_path(req['arms'],req['flex'],draft_points=req.get('draft_points'),continuous_u=True)
                    except ValueError:
                        if req['flex']!=6.:raise exc
                        data=compile_path(req['arms'],.5,compact=True,draft_points=req.get('draft_points'))
                        data['reason']=str(exc)
                data['pairs']=strips(data['parts'],req['jacket_r'])
                print(json.dumps(data,allow_nan=False),flush=True)
                continue
            if req.get('side')=='bare':
                from bare import bare
                print(json.dumps(bare(req['job'])[0],allow_nan=False),flush=True)
                continue
            if req.get('side')=='window':
                from bend import Assembly
                job=req['job']
                ports.validate(job['cfg'],job['ends'])
                route=Assembly(job)
                print(json.dumps(route.preview(),allow_nan=False),flush=True)
                continue
            if req.get('side'):
                print(json.dumps(staged_tail(req),allow_nan=False,separators=(',',':')),flush=True)
                continue
            ports.validate(req['cfg'],req['ends'])
            cfg=req['cfg']
            if any(g.get('fold') or g.get('via') for g in cfg.get('lead_guides',{}).values()):
                from bend import Assembly
                route=Assembly(req)
                print(json.dumps(route.preview(),allow_nan=False,separators=(',',':')),flush=True)
                continue
            route=Route(req)
            layers=any(getattr(t,'nodes',False) or (getattr(t,'fan',0) or 0)>6 for t in route.turns)
            wires={}
            for k,e,turn in zip('ab',route.ends,route.turns):
                if layers:
                    from bend import checked_lead,CORE_KEYS
                    pins=cfg['map_'+k]
                    for key,num in zip(CORE_KEYS,pins):
                        name=k.upper()+'.'+key
                        wires[name]=checked_lead(e,num,pins,getattr(route,k),route.r,turn,cfg.get('flex',6),name)
                elif getattr(turn,'fan',None):
                    preflight_fan(e,cfg['map_'+k],turn,route.r,cfg.get('flex',6),k)
            if layers:
                from clearance import preflight
                preflight(wires,route.ends,route.r)
            data=route.preview()
            if cfg.get('shortest') and not cfg.get('boxes') and not cfg.get('via') and not cfg.get('lead_turns') and not cfg.get('lead_guides'):
                try:data['straight_lead_total']=Route(dict(req,cfg=dict(cfg,shortest=False))).preview()['total']
                except ValueError:pass
            response=json.dumps(data,allow_nan=False,separators=(',',':'))
        except Exception as exc:
            from route_issue import issue_from
            failure={'error':str(exc) or type(exc).__name__}
            issue=issue_from(exc)
            if issue is not None:failure['route_issue']=issue
            response=json.dumps(failure,allow_nan=False)
        print(response,flush=True)

if __name__=='__main__':main()
