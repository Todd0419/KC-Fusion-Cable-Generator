"""Analytic annuli and tubular rational surfaces, exported with body names and colours."""
import numpy as np
from backend import (P, gp_Dir, gp_Ax2, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeEdge,
                     BRepBuilderAPI_MakeWire, TopoDS, good, IFSelect_RetDone)
from OCP.Geom import Geom_BSplineSurface
from OCP.TColgp import TColgp_Array2OfPnt
from OCP.TColStd import TColStd_Array1OfReal, TColStd_Array1OfInteger, TColStd_Array2OfReal
from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid
from OCP.BRepLib import BRepLib
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder,BRepPrimAPI_MakeBox
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut,BRepAlgoAPI_Fuse
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorGen
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString as Str
from OCP.TDataStd import TDataStd_Name
from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCP.STEPCAFControl import STEPCAFControl_Writer

COLORS = {'黑':'242830','白':'F4F4EF','紅':'CF3432','綠':'168C52','黃':'FFCB2B','棕':'88472D',
          'Jacket':'30353D','A':'267887','B':'3360A5','Housing':'E8DFC5'}
CIRCLE = np.array([[1,0],[1,1],[0,1],[-1,1],[-1,0],[-1,-1],[0,-1],[1,-1],[1,0]])
WEIGHTS = np.array([1.,.5**.5]*4+[1.])

def array(values,integer=False):
    result = (TColStd_Array1OfInteger if integer else TColStd_Array1OfReal)(1,len(values))
    for i,v in enumerate(values,1):
        result.SetValue(i,v)
    return result

def skin(knots,ctrl):
    # Tensor product: circle poles in U, centre and two local radius vectors in V.
    poles = ctrl[:,0:1] + CIRCLE @ ctrl[:,1:]
    n = len(ctrl)
    points,weights = TColgp_Array2OfPnt(1,9,1,n),TColStd_Array2OfReal(1,9,1,n)
    for j,row in enumerate(poles,1):
        for i,p in enumerate(row,1):
            points.SetValue(i,j,P(*p))
            weights.SetValue(i,j,WEIGHTS[i-1])
    return Geom_BSplineSurface(points,weights,array(range(5)),array(knots),
          array([3,2,2,2,3],True),array([4]+[2]*(len(knots)-2)+[4],True),2,3)

def tube(knots,ctrl):
    surf=skin(knots,ctrl)
    sew=BRepBuilderAPI_Sewing(1.e-7)
    sew.Add(BRepBuilderAPI_MakeFace(surf,1.e-7).Face())
    for y in (knots[0],knots[-1]):
        edge=BRepBuilderAPI_MakeEdge(surf.VIso(y)).Edge()
        sew.Add(BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(edge).Wire(),True).Face())
    sew.Perform()
    shell=TopoDS.Shell_s(sew.SewedShape())
    solid=BRepBuilderAPI_MakeSolid(shell).Solid()
    if not BRepLib.OrientClosedSolid_s(solid):
        raise ValueError('管面無法封閉')
    good(solid,1)
    return solid

def write_parts(products,path):
    doc = TDocStd_Document(Str('MDTV-XCAF'))
    shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colors = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    for name,color,solid in products:
        obj = shapes.AddShape(solid,False)
        TDataStd_Name.Set_s(obj,Str(name))
        rgb = [v/255 for v in bytes.fromhex(COLORS.get(color,color))]
        colors.SetColor(obj,Quantity_Color(*rgb,Quantity_TOC_sRGB),XCAFDoc_ColorGen)
    writer = STEPCAFControl_Writer()
    writer.SetColorMode(True)
    writer.SetNameMode(True)
    if not writer.Transfer(doc) or writer.Write(str(path))!=IFSelect_RetDone:
        raise RuntimeError('STEP 匯出失敗')
