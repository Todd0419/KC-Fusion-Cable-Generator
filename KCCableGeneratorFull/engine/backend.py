import math, hashlib, itertools
from pathlib import Path
from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2, gp_Circ, gp_Trsf
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.Geom import Geom_BezierCurve
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipe
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRep import BRep_Builder
from OCP.GCPnts import GCPnts_AbscissaPoint
P=gp_Pnt
def read(file):
    r=STEPControl_Reader()
    if r.ReadFile(str(file))!=IFSelect_RetDone or not r.TransferRoots():
        raise ValueError('STEP read failed: '+str(file))
    return r.OneShape()
def parts(s,t):
    e=TopExp_Explorer(s,t)
    while e.More():
        yield e.Current()
        e.Next()
def bbox(s):
    b=Bnd_Box()
    BRepBndLib.AddOptimal_s(s,b,False,False)
    return b.Get()
def good(s,n):
    solids=list(parts(s,TopAbs_SOLID))
    if len(solids)!=n or not all(BRepCheck_Analyzer(q).IsValid() for q in solids):
        raise ValueError(f'Expected {n} valid solids; found {len(solids)}.')
def common(a,b):
    f=BRepAlgoAPI_Common(a,b)
    if not f.IsDone(): raise RuntimeError('Failed geometric intersection')
    return f.Shape()
