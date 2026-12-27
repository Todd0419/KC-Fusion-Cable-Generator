"""Local Generic-C and measured Generic-6P board-seat matcher. No STEP imports or solid-wide scans. All units in mm."""
import math
from .ports import add, sub, mean, unit, dot, cross, need, VOLUME

EPS=.005
HELP='請點支援的直立板座完整 U 形頂面或任一側凹槽底面（Generic-C 或 Generic-6P-vertical）；直角 Generic-6P-side 請點插口正面長邊。'

def shape(points,out,legacy=False):
    """Unordered straight segments; verify connectivity against every expected edge."""
    need(len(points)==8,HELP)
    a,b=max(points,key=lambda e:math.dist(*e))
    w=math.dist(a,b)
    n=round((w-2.9)/1.25)+1
    need(n in VOLUME and abs(w-2.9-(n-1)*1.25)<EPS,'頂面寬度不符合 Generic-C 6、7、8、10 或 12P。')
    need(not legacy or n==6,HELP)
    mid=mean((a,b))
    x=unit(sub(b,a))
    out=unit(out)
    need(abs(dot(x,out))<1e-5,HELP)
    y=unit(cross(x,out))
    if dot(sub(mean([mean(e) for e in points]),mid),y)>0:
        x,y=[-v for v in x],[-v for v in y]
    h=w/2
    arm=.81 if legacy else 1.175
    local=[(-h,0),(h,0),(h,-arm),(h-.5,-arm),(h-.5,-.4),(.5-h,-.4),(.5-h,-arm),(-h,-arm)]
    expected=[add(add(mid,x,u),y,v) for u,v in local]
    for p,q in zip(expected,expected[1:]+expected[:1]):
        need(sum((math.dist(a,p)<EPS and math.dist(b,q)<EPS) or
                 (math.dist(a,q)<EPS and math.dist(b,p)<EPS) for a,b in points)==1,HELP)
    # Nominal shell exit plane at 5.8, header rim at 4.8.
    # The supplied 6P model has the contact row 1.210 mm behind the long edge.
    center=add(add(mid,y,-(1.210 if legacy else 1.575)),out)
    return dict(part=f'Generic-{n}S-1.25C',count=n,center=center,row=x,exit=out,source=('Generic-6P-rim-v1' if legacy else 'Generic-C-rim-v1'))

def side_shape(segments,out):
    """Measured mouth-lip profile of the supplied Generic-6P-horizontal."""
    need(len(segments)==8,HELP)
    a,b=max(segments,key=lambda e:math.dist(*e))
    need(abs(math.dist(a,b)-9.15)<EPS,HELP)
    mid=mean((a,b))
    row,out=unit(sub(b,a)),unit(out)
    need(abs(dot(row,out))<1e-5,HELP)
    side=unit(cross(row,out))
    # Same handedness as shape(): notch / polarization side is -cross(row, exit).
    if dot(sub(mean([mean(e) for e in segments]),mid),side)>0:
        row,side=[-v for v in row],[-v for v in side]
    h=4.575
    outline=[(-h,0),(h,0),(h,-1.175),(h-.5,-1.175),(h-.5,-.4),
             (.5-h,-.4),(.5-h,-1.175),(-h,-1.175)]
    points=[add(add(mid,row,u),side,v) for u,v in outline]
    for p,q in zip(points,points[1:]+points[:1]):
        need(sum((math.dist(a,p)<EPS and math.dist(b,q)<EPS) or
                 (math.dist(a,q)<EPS and math.dist(b,p)<EPS) for a,b in segments)==1,HELP)
    return dict(part='Generic-6-contact',count=6,center=add(add(mid,side,-1.575),out),
                row=row,exit=out,source='Generic-6P-side-v1')


def xyz(pt):
    return [10*pt.x,10*pt.y,10*pt.z]

def normal(face):
    ok,v=face.evaluator.getNormalAtPoint(face.pointOnFace)
    need(ok,'無法取得端面外法線。')
    return unit([v.x,v.y,v.z])

def edges(face,count):
    import adsk.core as C
    need(face.isValid and face.edges.count==count and face.loops.count==1 and C.Plane.cast(face.geometry),HELP)
    result=[]
    for edge in face.edges:
        need(C.Line3D.cast(edge.geometry) and edge.startVertex and edge.endVertex,HELP)
        result.append((xyz(edge.startVertex.geometry),xyz(edge.endVertex.geometry)))
    return result

def rectangle(face,width,height):
    if face.edges.count!=4:return False
    try:
        seg=edges(face,4)
    except ValueError:return False
    lengths=sorted(math.dist(*e) for e in seg)
    return (all(abs(a-b)<EPS for a,b in zip(lengths,[width,width,height,height]))
            and abs(face.area*100-width*height)<.002)

def across_wall(face):
    """Only cross 0.50 x 1.00 mm groove walls; no enumeration of PCB faces."""
    for edge in face.edges:
        if abs(edge.length*10-.5)>EPS:continue
        for wall in edge.faces:
            if wall==face or not rectangle(wall,.5,1.):continue
            for other in wall.edges:
                if other==edge or abs(other.length*10-.5)>EPS:continue
                for linked in other.faces:
                    if linked!=wall:yield linked

def top(face):
    segments,out=edges(face,8),normal(face)
    try:port=shape(segments,out)
    except ValueError as original:
        try:port=shape(segments,out,legacy=True)
        except ValueError:raise original from None
    x,out,c=port['row'],port['exit'],port['center']
    half=(2.9+(port['count']-1)*1.25)/2
    targets=[add(add(c,out,-2),x,s*(half-.25)) for s in (-1,1)]
    floors=[f for f in across_wall(face) if rectangle(f,.5,.8) and dot(normal(f),out)>.99999]
    need(len(floors)==2 and all(sum(math.dist(xyz(f.centroid),p)<EPS for f in floors)==1 for p in targets),
         '兩側凹槽不符。請確認是支援的直立板座，且槽底未被簡化或分割。')
    return port,floors

def locate(face):
    need(face and face.isValid and face.body.isSolid,HELP)
    if face.edges.count==8:
        try:return face,top(face)[0]
        except ValueError as original:
            try:return face,side_shape(edges(face,8),normal(face))
            except ValueError:raise original from None
    need(rectangle(face,.5,.8),HELP)
    candidates=[]
    for adjacent in across_wall(face):
        if adjacent.edges.count!=8:continue
        try:port,floors=top(adjacent)
        except ValueError:continue
        if face in floors:candidates.append((adjacent,port))
    need(len(candidates)==1,'凹槽旁找不到唯一 U 形頂面。請直接點選完整頂面。')
    return candidates[0]
