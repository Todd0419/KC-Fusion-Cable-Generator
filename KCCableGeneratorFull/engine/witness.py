"""Independent static witness sections. No assembly or connector is loaded."""
import json,math,os,sys
from pathlib import Path

from OCP.gp import gp_Pnt,gp_Ax2,gp_Dir
from OCP.BRepPrimAPI import BRepPrimAPI_MakeTorus
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.STEPControl import STEPControl_Writer,STEPControl_Reader,STEPControl_AsIs
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp

def require(ok,msg):
    if not ok:raise ValueError(msg)

def build(folder):
    job=json.loads((folder/'input.json').read_text('utf8'))
    mode=job['mode']
    require(type(mode)==int and 0<=mode<=5,'未知工位')
    # Modes 1/2/3/4 accept only a six-pair cross-section. No 3P dimensions inherited.
    pairs=3 if mode in (0,5) else 6
    jacket=mode in (1,4,5)
    count=1 if jacket else pairs*2
    d=.70 if mode==0 else float(job['diameter'])
    pitch=1.25 if mode==0 else (0 if jacket else float(job['pitch']))
    require(.1<=d<=20 and (jacket or d<pitch<=30),'直徑或節距無效。平排需節距大於芯徑以驗證淨距。')
    r=d/2
    inside=[1.30,5.,2.,5.,None,5.][mode]
    if mode==4:inside=float(job['inside'])
    require(.1<=inside<=100,'U 內側 R 應由使用者提供')
    R=inside+r
    angle=math.pi if mode==4 else math.pi/2
    expected=math.pi*r*r*R*angle
    writer=STEPControl_Writer()
    for i in range(count):
        z=(i-(count-1)/2)*pitch
        axis=gp_Ax2(gp_Pnt(-R,0,z),gp_Dir(0,0,1),gp_Dir(1,0,0))
        body=BRepPrimAPI_MakeTorus(axis,R,r,angle).Shape()
        require(BRepCheck_Analyzer(body).IsValid(),'無效掃掠')
        require(writer.Transfer(body,STEPControl_AsIs)==IFSelect_RetDone,'轉換失敗')
    file=folder/'trial.step'
    require(writer.Write(str(file))==IFSelect_RetDone,'寫入失敗')
    note=f'STATIC ONLY NOT FOR MANUFACTURE - {pairs} PAIRS - '+('JACKET' if jacket else 'FLAT CORES')+f' - INNER {inside:g} CENTER {R:g} DIA {d:g} MM - NO HOUSING'
    raw=file.read_bytes()
    require(raw.count(b'FILE_DESCRIPTION((')==1,'警示標頭錯誤')
    file.write_bytes(raw.replace(b'FILE_DESCRIPTION((',b"FILE_DESCRIPTION(('"+note.encode()+b"',"))
    reader=STEPControl_Reader()
    require(reader.ReadFile(str(file))==IFSelect_RetDone and reader.TransferRoots()>0,'回讀失敗')
    shapes=[]
    it=TopExp_Explorer(reader.OneShape(),TopAbs_SOLID)
    while it.More():
        body=it.Current()
        require(BRepCheck_Analyzer(body).IsValid(),'回讀無效')
        g=GProp_GProps()
        BRepGProp.VolumeProperties_s(body,g)
        require(abs(g.Mass()/expected-1)<1.e-6,'掃掠體積不符')
        box=Bnd_Box()
        BRepBndLib.AddOptimal_s(body,box,False,False)
        x,y,z,X,Y,Z=box.Get()
        require(abs(y)<1.e-6 and abs(Y-(R+r))<1.e-6 and abs(X-r)<1.e-6 and abs(x-(-R if mode!=4 else -2*R-r))<1.e-6,'出線基準或包絡不符')
        require(mode!=0 or Y<=2.+1.e-7,'超出 2 mm')
        for prev in shapes:
            dist=BRepExtrema_DistShapeShape(body,prev)
            require(dist.IsDone() and dist.Value()>=pitch-d-1e-7 and dist.Value()>0,'芯線接觸或穿透')
        shapes.append(body)
        it.Next()
    require(len(shapes)==count,'回讀數量不符')
    (folder/'result.json').write_text(json.dumps(dict(pairs=pairs,bodies=count,inside=inside,center=R,outer=Y,d=d,angle=round(math.degrees(angle)),gap=pitch-d if count>1 else None)),encoding='utf8')

if __name__=='__main__':
    try:build(Path(sys.argv[1]))
    except Exception as e:sys.exit(str(e))
