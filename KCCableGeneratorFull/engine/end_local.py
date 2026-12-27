"""Replace only an exposed end. All distances in assembly mm."""
import numpy as np
from path_first import Curve,compile_path,root_run
from ports import need

def reverse(parts):
    return [[label,points[::-1]] for label,points in parts[::-1]]

def suffix(parts,s):
    c=Curve(parts)
    need(1<s<c.length-1,'接續位置超出鎖定曲線。')
    for i,h in enumerate(c.start):
        if abs(s-h)<1.e-7:return parts[i:]
    i=int(np.searchsorted(c.start,s)-1)
    t=float(np.interp(s,c.arc[i],c.grid))
    a=c.ctrl[i];b=a[:-1]*(1-t)+a[1:]*t
    d=b[:-1]*(1-t)+b[1:]*t
    e=d[0]*(1-t)+d[1]*t
    return [[parts[i][0],[e.tolist(),d[1].tolist(),b[2].tolist(),a[-1].tolist()]]]+parts[i+1:]

def local(parts,port,spec,key):
    mid=suffix(parts,spec['anchor'])
    tip=np.asarray(mid[0][1][0])
    axis=tip-mid[0][1][1]
    axis/=np.linalg.norm(axis)
    origin=np.asarray(port['center'])
    initial=np.asarray(port['exit'])
    first,last,R=spec['shape']
    arms=[[[p,u],[p+u*length,None]] for p,u,length in [(origin,initial,first),(tip,axis,last)]]
    pts=[origin+np.asarray(x) for x in spec['xyz']]
    section=compile_path(arms,.5,draft_points=pts,layout_cap=R,sample=True)
    lead=[[key+' 端 '+n,q] for n,q in section['parts']]
    need(np.linalg.norm(np.asarray(lead[-1][1][-1])-tip)<1e-7,'剝口未接合。')
    return lead+mid,section['length']

def compose(req):
    specs=req['specs']
    parts=req['base']['parts']
    length=Curve(parts).length
    need(sum(v['anchor'] for v in specs.values())<length-1,'端部替換段重疊。')
    runs={}
    for k,e in zip('AB',req['ends']):
        if k not in specs:continue
        try:
            parts,runs[k]=local(reverse(parts) if k=='B' else parts,e,specs[k],k)
            if k=='B':parts=reverse(parts)
        except ValueError as exc:raise ValueError(k+' 端｜'+str(exc)) from exc
    c=Curve(parts)
    need(len(parts)<=32,'端部曲線合計超過 32 段，請減少轉折。')
    expected=length+sum(runs[k]-specs[k]['anchor'] for k in specs)
    need(abs(c.length-expected)<1.e-5,'鎖定中段弧長有異，保留原稿。')
    return dict(req['base'],parts=parts,runs=runs,length=c.length,
                roots=[root_run(c,k) for k in 'AB'],path=c.at(np.linspace(0,c.length,513))[0].tolist())
