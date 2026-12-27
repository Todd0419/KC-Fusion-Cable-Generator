"""Small, local edits to the staged control polygon, in mm."""
import math
from . import ports as p

def points(draft,ends):
    lengths,extra,_=draft
    a,b=[p.add(e['center'],e['exit'],v) for e,v in zip(ends,lengths)]
    return [ends[0]['center'],a,*extra,b,ends[1]['center']]

def segments(q):
    return [math.dist(a,b) for a,b in zip(q,q[1:])]

def compatible(q,t):
    def directions(path):
        return [p.unit(p.sub(b,a)) for a,b in zip(path,path[1:])]
    u,v=directions(q),directions(t)
    if any(p.dot(a,b)<.94 for a,b in zip(u,v)):return False
    for a,b,c,d in zip(u,u[1:],v,v[1:]):
        x,y=p.cross(a,b),p.cross(c,d)
        if math.hypot(*x)<1.e-7:
            if math.hypot(*y)>1.e-7 or p.dot(a,b)<0:return False
        elif math.hypot(*y)<1.e-7 or p.dot(p.unit(x),p.unit(y))<1.-1.e-9:return False
    return True

def suggest(draft,ends,locks,compile_one,verify):
    q=points(draft,ends)
    names=['A']+[str(i+1) for i in range(len(q)-4)]+['B']
    fixed=set(locks.upper().replace('，',' ').replace(',',' ').split())
    p.need(fixed.issubset(names),'鎖定欄請填現有點 A、B 或中間點編號，以逗號分隔。')
    lengths=segments(q)
    for i,h in enumerate(lengths):
        p.need(h>=1.-1.e-8,f'第 {i+1} 段長 {h:.3f}，不足 1 mm，請先手動拉長 {1-h:.3f} mm。')
    def variants():
        yield draft
        # Slide one vertex along an incident segment; never extend a terminal tail.
        for step in (.5,1.,1.5,2.,3.,4.):
            for i,name in enumerate(names,1):
                if name in fixed:continue
                for neighbor in ([0] if name=='A' else [-1] if name=='B' else [i-1,i+1]):
                    for delta in (step,-step):
                        roots,extra,sel=draft
                        roots=list(roots);extra=list(extra)
                        if name in ('A','B'):
                            k=int(name=='B')
                            roots[k]=round(roots[k]+delta,8)
                            if not 1<=roots[k]<=10000:continue
                        else:
                            extra[i-2]=p.add(q[i],p.unit(p.sub(q[i],q[neighbor])),delta)
                        yield roots,extra,sel
            if not fixed.intersection(('A','B')) and len(names)==2:
                for a,b in [(step,step),(step,-step),(-step,step)]:
                    roots=[round(x+y,8) for x,y in zip(draft[0],(a,b))]
                    if min(roots)>=1 and max(roots)<=10000:yield roots,[],draft[2]
    original=None
    failure=''
    checks=tries=0
    for cand in variants():
        t=points(cand,ends)
        h=segments(t)
        if min(h)<1.-1e-8 or not compatible(q,t):
            if not failure:failure='原地折返或端點方向衝突，請分開相鄰轉折。'
            continue
        # Incident segments keep their positive projections. No edit may sweep across a pinned vertex.
        blocked=False
        for j,name in enumerate(names,1):
            if name not in fixed:continue
            for i in range(1,len(q)-1):
                if i!=j and p.dot(p.sub(q[i],q[j]),p.sub(t[i],q[j]))<=0:blocked=True
        if blocked:continue
        if cand!=draft and max(b-a for a,b in zip(lengths,h))<.01:continue
        if tries>=48 or checks>=7:break
        tries+=1
        try:
            path=compile_one(t)
            if cand is draft:original=path['length']
            checks+=1
            verify(path)
        except ValueError as ex:
            if getattr(ex,'code','').startswith('ENV'):raise
            if not failure:failure=str(ex)
            continue
        changes=[f'{n} 移 {math.dist(a,b):.2f}' for n,a,b in zip(names,q[1:],t[1:]) if math.dist(a,b)>1.e-6]
        deltas=[f'段{i} {b-a:+.2f}' for i,(a,b) in enumerate(zip(lengths,h),1) if abs(b-a)>.001]
        old=original if original is not None else sum(lengths)
        label='原圓滑中心線' if original is not None else '原尖角折線（原曲線不成立）'
        msg=f"骨架折線 {sum(lengths):.3f} → {sum(h):.3f}（{sum(h)-sum(lengths):+.3f}）mm。{label} {old:.3f} → 候選中心線 {path['length']:.3f}（{path['length']-old:+.3f}）mm。"
        if changes:msg+='原限制 '+failure+'\n'+ '、'.join(changes)+' mm。骨架 '+ '、'.join(deltas)+' mm。'
        else:msg+='就地圓滑，控制點未移。'
        return cand,path,msg
    raise ValueError('目前未找到可用局部調整。'+failure+' 鎖定 '+('、'.join(sorted(fixed)) or '無')+'；每點限 4 mm。請調整受限段或解除該點鎖定。')
