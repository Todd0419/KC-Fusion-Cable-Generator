"""Independent dimensional checks against named STEP products, using the requested pose."""
import math
import numpy as np
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TDF import TDF_LabelSequence
from OCP.XCAFDoc import XCAFDoc_ShapeTool,XCAFDoc_DocumentTool
from OCP.TDocStd import TDocStd_Document
from OCP.TDataStd import TDataStd_Name
from OCP.TCollection import TCollection_ExtendedString
from OCP.GeomAbs import GeomAbs_Plane,GeomAbs_Cylinder
from OCP.TopAbs import TopAbs_REVERSED
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from backend import IFSelect_RetDone,parts,TopAbs_SOLID,TopAbs_FACE,TopoDS,BRepAdaptor_Surface,good,bbox

def require(cond,msg):
    if not cond:
        raise ValueError(msg)

def near(a,b,why,eps=1.e-7):
    require(np.allclose(a,b,atol=eps,rtol=0),why)

def named_solids(path,count=13):
    doc=TDocStd_Document(TCollection_ExtendedString('MDTV-XCAF'))
    reader=STEPCAFControl_Reader()
    require(reader.ReadFile(str(path))==IFSelect_RetDone and reader.Transfer(doc),'STEP 讀取失敗')
    tool=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    labels=TDF_LabelSequence()
    tool.GetFreeShapes(labels)
    require(labels.Length()==count,'STEP 產品數量不符')
    result={}
    for i in range(1,count+1):
        label=labels.Value(i)
        name=TDataStd_Name()
        require(label.FindAttribute(TDataStd_Name.GetID_s(),name),'缺少名稱')
        key=name.Get().ToExtString()
        require(key not in result,'實體名稱重複')
        shape=XCAFDoc_ShapeTool.GetShape_s(label)
        good(shape,1)
        result[key]=next(parts(shape,TopAbs_SOLID))
    return result

from clearance import limits
