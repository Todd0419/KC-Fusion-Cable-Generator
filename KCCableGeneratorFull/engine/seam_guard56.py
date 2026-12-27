"""Reject curvature regressions in unverified, same-segment smoothing drafts."""
import numpy as np
from path_first import Curve
from ports import core_limit,jacket_limit

def zone_peak(curve,index,lo,hi):
    s=curve.arc[index]
    left,right=max(lo,float(s[0])),min(hi,float(s[-1]))
    if left>right:return None
    inside=curve.peak[index][(s>=left)&(s<=right)]
    t=np.interp([left,right],s,curve.grid)
    _,d,dd=Curve.eval(curve.ctrl[index],t)
    k=np.linalg.norm(np.cross(d,dd),axis=1)/np.linalg.norm(d,axis=1)**3
    return max(float(k.max()),float(inside.max()) if len(inside) else 0.)

def seam_cos(c,i):
    x=c.ctrl[i,3]-c.ctrl[i,2];y=c.ctrl[i+1,1]-c.ctrl[i+1,0]
    norm=np.linalg.norm(x)*np.linalg.norm(y)
    return float(x@y/norm) if norm else -1.

def regression(before,after,a,b,jacket,core):
    if before.labels!=after.labels:
        return '順線候選變更了路段結構，未通過完整預覽，不覆蓋原路徑。'
    for i in range(len(after.labels)-1):
        gap=np.linalg.norm(after.ctrl[i,3]-after.ctrl[i+1,0])
        align=seam_cos(after,i)
        if gap>1e-6 or align+1e-6<min(seam_cos(before,i),.9999):
            return f'{after.labels[i+1]} 接點變差，保留原路徑。'
    oldzones=((0,a,core),(a,before.length-b,jacket),(before.length-b,before.length,core))
    newzones=((0,a,core),(a,after.length-b,jacket),(after.length-b,after.length,core))
    peak=(0.,None)
    for i,label in enumerate(after.labels):
        for (l,h,_),(l2,h2,limit) in zip(oldzones,newzones):
            k=zone_peak(after,i,l2,h2)
            if k is None:continue
            prior=zone_peak(before,i,l,h)
            bound=max(1./limit,prior if prior is not None else 0.)
            if k>bound+max(1e-6,bound*1e-4):
                if k>peak[0]:peak=(k,label)
    if peak[1]:return f'{peak[1]} 順線後新增或加劇急彎（R {1./peak[0]:.3f} mm），保留原路徑。'
    return ''

def request(job,after):
    cfg=job['cfg']
    try:
        from tail_protection import TailProtection
        before,candidate=Curve(cfg['path_lock']),Curve(after)
        issue=regression(before,candidate,float(cfg['a']),float(cfg['b']),jacket_limit(cfg),core_limit(cfg))
        if issue:return issue
        if not TailProtection(job,before).matches(after,candidate,require_all_loose=True):
            return '順線候選改變已驗收散線，保留原路徑。'
        return ''
    except (ValueError,FloatingPointError):
        return '順線候選曲線退化，保留原路徑。'
