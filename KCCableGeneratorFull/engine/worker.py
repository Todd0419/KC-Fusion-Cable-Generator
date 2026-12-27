import os,sys,json,math,hashlib
from pathlib import Path
base=Path(__file__).resolve().parent
sys.path[:0]=[str(base),str(base.parent)]
import ports
from bend import Assembly
import cad,checks,contacts
from backend import gp_Trsf,BRepBuilderAPI_Transform,parts,TopAbs_FACE,TopoDS
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp

def transformed(s,rotation,offset):
    m=gp_Trsf()
    m.SetValues(*[float(x) for row,d in zip(rotation,offset) for x in [*row,d]])
    return BRepBuilderAPI_Transform(s,m,True).Shape()

def describe(body):
    for f in parts(body,TopAbs_FACE):
        props=GProp_GProps()
        BRepGProp.SurfaceProperties_s(TopoDS.Face_s(f),props,1e-7)
        yield props.CentreOfMass().Coord(),props.Mass()

def cover(port):
    """Visible housing envelope only, from header rim to cable exit plane."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    width=2.9+(port['count']-1)*1.25
    x=port['row']
    z=[-v for v in port['exit']]
    y=ports.cross(z,x)
    center=port['center']
    middle=ports.add(center,z,.5)
    block=BRepPrimAPI_MakeBox(gp_Pnt(-width/2,-1.6,0),width,3.2,1.).Shape()
    body=transformed(block,list(zip(x,y,z)),center)
    def group(d,offset,area):
        return dict(area=area,points=[ports.add(middle,d,k*offset) for k in (-1,1)])
    spec=group(z,.5,width*3.2)
    spec['sides']=[group(x,width/2,3.2),group(y,1.6,width)]
    return body,spec

def build(folder,layout=False):
    req=json.loads((folder/'request.json').read_text(encoding='utf8'))
    cfg,ends=req['cfg'],req['ends']
    ports.need(layout==('layout_r' in cfg),'試畫檔必須獨立輸出。')
    ports.validate(cfg,ends)
    shape=Assembly(req)
    if cfg.get('lead_guides'):ports.check_core_bends(cfg,shape.guide_details())
    result=folder/'cable.step'
    ids=ports.wire_roles(cfg)
    roles=ports.roles(ends,cfg)
    products=[(name,shape.colors[name],cad.tube(*shape.geometry[name])) for name in ids]
    marks={k:dict(points=ctrl[[0,-1],0].tolist(),area=math.pi*(shape.outer if k=='Jacket' else shape.r)**2)
           for k,(knots,ctrl) in shape.geometry.items()}
    colors=dict(shape.colors)
    for key,port in zip(roles[len(ids):],ends):
        solid,marks[key]=cover(port)
        products.append((key,'Housing',solid))
        colors[key]='Housing'
    cad.write_parts(products,str(result))
    if layout:
        tag=f"STATIC LAYOUT ONLY - NOT FOR MANUFACTURE - exposed core trial R {cfg['layout_r']:g} mm - unqualified"
        if cfg.get('kc_sample'):tag+=' - KC 28 3P SAMPLE ASSUMED SECTION - S AND FATIGUE UNTESTED'
        if cfg.get('fit5'):tag+=' - JACKET CONTACT R5 CENTER MIN 7.05 MM'
        if cfg.get('flat_end'):tag+=' - '+cfg['flat_end']+' FLAT 2MM INNER 1.30 NO HOUSING CHECK'
    elif cfg.get('route_r'):
        tag=f"STATIC CAD FIT - NOT A MANUFACTURER LIMIT - {cfg['cable_type']} - CORE R {ports.core_limit(cfg):g} - JACKET R {ports.jacket_limit(cfg):g} MM"
        if cfg['cable_type']=='26-3P':tag+=' - ESTIMATED NOT MEASURED'
    if layout or cfg.get('route_r'):
        data=result.read_bytes()
        ports.need(data.count(b'FILE_DESCRIPTION((')==1,'STEP 警示標頭無法確認')
        result.write_bytes(data.replace(b'FILE_DESCRIPTION((',b"FILE_DESCRIPTION(('"+tag.encode('ascii')+b"',"))
    bodies=contacts.named_solids(str(result),len(roles))
    ports.need(set(bodies)==set(roles),'回讀實體名稱不符')
    qa=checks.verify({k:bodies[k] for k in ids},shape)
    qa.update(valid_solids=len(bodies),visible_housings=len(bodies)-len(ids))
    view=shape.preview()
    report=dict(request=req,qa=qa,marks=marks,total=shape.main+shape.a+shape.b,
                main=shape.main,radius=shape.spine.radius,profile=shape.spine.profile,colors=colors,
                centerline=view['path'],leads=view.get('leads'),angles=view.get('angles'),
                lead_dimensions=qa.get('lead_dimensions'))
    for k,s in bodies.items():
        ports.need(ports.identify(list(describe(s)),report)==k,'組立座標 STEP 端點錯誤')
    report['sha256']=hashlib.sha256(result.read_bytes()).hexdigest()
    (folder/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')

if __name__=='__main__':
    try:build(Path(sys.argv[1]),sys.argv[2:]==['--layout'])
    except Exception as e:sys.exit(str(e) or type(e).__name__)
