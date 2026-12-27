"""Fixed jacket arc between the two strip planes, in millimetres.
A geometric model with a preferred bending direction, not a physical gravity solver.
"""
import math
import numpy as np

ARC_TOL=0.001
P=np.polynomial.polynomial

class ShortCable(ValueError):
    def __init__(self,chord,length):
        self.chord=float(chord)
        self.length=length
        self.deficit=float(chord-length)
        super().__init__(f'主段線長不足。兩剝口直線距離 {chord:.4f} mm，固定弧長 {length:.4f} mm，'
                         f'至少短缺 {self.deficit:.4f} mm。請拉近接頭或增加線長。')

def choose(original,d,length,angle):
    """Match arc length without moving strip planes or changing endpoint tangents.
    Enumerate endpoint handle lengths and smooth single-bow profiles. For each,
    solve the convex length function on its rising branch, then score curvature.
    """
    chord=float(np.linalg.norm(d))
    if chord>length+1.e-8:
        raise ShortCable(chord,length)
    n=d/chord
    rad=math.radians(angle)
    axis=np.array([math.sin(rad),0.,-math.cos(rad)])
    axis-=n*(axis@n)
    axis/=np.linalg.norm(axis)
    nodes,weights=np.polynomial.legendre.leggauss(96)
    t=(nodes+1)/2
    weights=weights/2
    def derivative(c):
        return P.polyval(t,P.polyder(c)).T
    natural=float(np.linalg.norm(derivative(original),axis=1)@weights)
    result=dict(target_mm=length,cut_chord_mm=chord,excess_over_chord_mm=max(0.,length-chord),
                free_profile_arc_mm=natural,preferred_angle_deg=angle,direction=axis.tolist(),
                amplitude_mm=0.,handle_ratio=1.,shape_factor=0.)
    if abs(natural-length)<1.e-8:
        return original,result
    if length<=chord+1.e-8:
        raise ValueError('固定弧長只夠直線，但剝口切向未對齊。請拉近接頭或調整轉角。')

    # The extra displacement and its first two derivatives vanish at both ends.
    # b(0.5) = 1. Handles scale the original quintic about its zero-slope form.
    zero=np.zeros((9,3))
    zero[0]=original[0]
    zero[3:6]=np.array([10.,-15.,6.])[:,None]*d
    handles=np.pad(original,((0,3),(0,0)))-zero
    k=np.array([-.25,0.,.35,.7,1.,1.35,1.65])
    profiles=[]
    for f in k:
        b=P.polymul([0.,0.,0.,64.,-192.,192.,-64.],[1+f,-4*f,4*f])
        profiles.append(np.pad(b,(0,9-len(b)))[:,None]*axis)
    scales=np.array([1.,.9,1.1,.8,1.2,.7,1.3,.6,1.4,.5,1.5,.4,.3,.2,.12])
    bases=zero[None]+scales[:,None,None]*handles
    base=np.repeat(bases,len(k),axis=0)
    displ=np.tile(np.array(profiles),(len(scales),1,1))
    def deriv(c):
        return P.polyval(t,P.polyder(c,axis=1).transpose(1,0,2)).transpose(0,2,1)
    v=deriv(base)
    m=deriv(displ)
    vv=np.sum(v*v,axis=2)
    vm=2*np.sum(v*m,axis=2)
    mm=np.sum(m*m,axis=2)
    def arc(h):
        h=h[:,None]
        return np.sqrt(np.maximum(0.,vv+h*(vm+h*mm)))@weights
    lo=np.zeros(len(v))
    hi=np.full(len(v),2.*length)
    # If the zero-amplitude curve is too long, seek the minimum before
    # discarding the candidate. Length is convex in the signed amplitude.
    high=arc(lo)>length
    if high.any():
        left=lo.copy()
        right=hi.copy()
        for _ in range(38):
            x=(left+right)*.5
            a=x[:,None]
            slope=((vm*.5+a*mm)/np.sqrt(np.maximum(1.e-18,vv+a*(vm+a*mm))))@weights
            left=np.where(slope<0,x,left)
            right=np.where(slope<0,right,x)
        lo[high]=left[high]
    possible=(arc(lo)<=length+1.e-9)&(arc(hi)>=length)
    if not possible.any():
        raise ValueError('直線距離足夠，但指定切向與長度下找不到可行曲線。請增加線長或減少轉角。')
    for _ in range(48):
        x=(lo+hi)*.5
        small=arc(x)<length
        lo=np.where(small,x,lo)
        hi=np.where(small,hi,x)
    amp=(lo+hi)*.5
    coeff=base+displ*amp[:,None,None]
    velocity=deriv(coeff)
    accel=deriv(P.polyder(coeff,axis=1))
    speed=np.linalg.norm(velocity,axis=2)
    curvature=np.linalg.norm(np.cross(velocity,accel),axis=2)/np.maximum(speed,1.e-10)**3
    peak=curvature.max(1)
    feasible=possible & (peak<=.1) & (velocity[:,:,1]>=-.65*speed).all(1)
    if not feasible.any():
        raise ValueError('在指定方向找不到符合本版曲率與前進方向限制的固定長度路徑。請調整端距、轉角或彎曲方向。')
    # Favour low bending energy and limit local concentration of the bend.
    score=length*((curvature**2*speed)@weights)+.08*(length*peak)**2
    ix=int(np.argmin(np.where(feasible,score,np.inf)))
    result.update(amplitude_mm=float(amp[ix]),handle_ratio=float(scales[ix//len(k)]),
                  shape_factor=float(k[ix%len(k)]))
    return coeff[ix],result

def check_axis(wall,length):
    """Readback only. Integrate the centre of the outer jacket over its recovered
    Bézier spans, independently of the pose solver and intended station grid.
    """
    centres=wall[:,:,0]
    nodes,weights=np.polynomial.legendre.leggauss(12)
    t=(nodes+1.)/2.
    basis=3*np.stack(((1-t)**2,2*t*(1-t),t**2),axis=1)
    derivative=basis@np.diff(centres,axis=1)
    actual=float(np.sum(np.linalg.norm(derivative,axis=-1)@(weights/2)))
    error=abs(actual-length)
    if not math.isfinite(error) or error>ARC_TOL:
        raise ValueError(f'STEP 回讀弧長誤差 {error:.6f} mm，超出 {ARC_TOL} mm')
    # A second check uses no quadrature: the true length lies between the
    # total chord length and the lengths of the cubic control polygons.
    for _ in range(9):
        lower=float(np.linalg.norm(centres[:,-1]-centres[:,0],axis=1).sum())
        upper=float(np.linalg.norm(np.diff(centres,axis=1),axis=2).sum())
        if upper-lower<=ARC_TOL*.25:
            break
        a,b,c,d=centres.transpose(1,0,2)
        ab,bc,cd=(a+b)/2,(b+c)/2,(c+d)/2
        x,z=(ab+bc)/2,(bc+cd)/2
        m=(x+z)/2
        centres=np.stack([a,ab,x,m,m,z,cd,d],axis=1).reshape(-1,4,3)
    if lower<length-ARC_TOL or upper>length+ARC_TOL or not lower-1.e-8<=actual<=upper+1.e-8:
        raise ValueError('STEP 主軸弧長上下界未通過定長複驗')
    return dict(step_axis_mm=actual,absolute_error_mm=error,tolerance_mm=ARC_TOL,
                lower_bound_mm=lower,upper_bound_mm=upper)
