"""Conservative displacement bound for corresponding cubic Bézier spans."""
import math

def blend(a,b,t=.5):
    return [(1-t)*x+t*y for x,y in zip(a,b)]

def split(c,t=.5):
    a,b,d=(blend(c[k],c[k+1],t) for k in range(3))
    e,f=blend(a,b,t),blend(b,d,t)
    g=blend(e,f,t)
    return [c[0],a,e,g],[g,f,d,c[3]]

def certify(before,after,cap=.5):
    if len(before)!=len(after) or [x[0] for x in before]!=[x[0] for x in after]:
        return None
    best=(0.,0,0.)
    upper=0.
    for i,((_,a),(_,b)) in enumerate(zip(before,after)):
        if len(a)!=4 or len(b)!=4 or any(len(p)!=3 for p in [*a,*b]):
            return None
        c=[[y-x for x,y in zip(u,v)] for u,v in zip(a,b)]
        todo=[(c,0.,1.,0)]
        while todo:
            d,lo,hi,depth=todo.pop()
            bound=max(math.hypot(*q) for q in d)
            if not math.isfinite(bound):return None
            left,right=split(d)
            mid=(lo+hi)*.5
            for t,q in ((lo,d[0]),(hi,d[-1]),(mid,left[-1])):
                value=math.hypot(*q)
                if not math.isfinite(value) or value>cap:return None
                if value>best[0]:best=(value,i,t)
            if bound<=cap-1e-9 and (bound<=best[0]+.001 or depth>=12):
                upper=max(upper,bound)
            elif depth>=12:
                return None
            else:
                todo.extend(((left,lo,mid,depth+1),(right,mid,hi,depth+1)))
    if not before:return None
    value,i,t=best
    return dict(bound_mm=upper,sample_mm=value,limit_mm=cap,span=before[i][0],
                point_before=split(before[i][1],t)[0][-1],point_after=split(after[i][1],t)[0][-1])
