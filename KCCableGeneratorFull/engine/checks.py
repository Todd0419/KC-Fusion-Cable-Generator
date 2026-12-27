"""STEP read-back checks for this generator. Distances are conservative bounds, in mm."""
import itertools
import math
import numpy as np
from backend import parts,TopAbs_FACE,BRepAdaptor_Surface,TopoDS
from OCP.GeomAbs import GeomAbs_Plane,GeomAbs_BSplineSurface
from OCP.TopAbs import TopAbs_REVERSED
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from cad import CIRCLE,WEIGHTS

from contacts import require,near,named_solids,limits
from ports import wire_roles,core_keys
from fixed_length import check_axis

def recover(surface,knots,expected):
    # OCC may omit the coincident ninth U pole when it restores periodicity.
    m,n = surface.NbUPoles(),surface.NbVPoles()
    require(m in (8,9) and surface.UDegree()==2 and surface.VDegree()==3 and
            surface.NbVKnots()==len(knots) and n==len(expected),'STEP 曲面結構不符')
    near([surface.VKnot(i+1) for i in range(len(knots))],knots,'軸向節點改變')
    near([surface.UKnot(i+1) for i in range(surface.NbUKnots())],range(5),'截面節點改變')
    require(all(surface.VMultiplicity(i)==2 for i in range(2,len(knots))),'接續階數不符')
    require(all(surface.UMultiplicity(i)==2 for i in range(2,5)),'圓弧階數不符')
    xyz = np.array([[surface.Pole(i,j).Coord() for i in range(1,m+1)] for j in range(1,n+1)])
    weights = np.array([[surface.Weight(i,j) for i in range(1,m+1)] for j in range(1,n+1)])
    near(weights,WEIGHTS[:m],'截面權重不符',1.e-10)
    c = (xyz[:,0]+xyz[:,4])/2
    uv = xyz[:,[0,2]]-c[:,None]
    near(c[:,None]+CIRCLE[:m]@uv,xyz,'截面無法還原')
    control = np.concatenate((c[:,None],uv),axis=1)
    near(control,expected,'STEP 與指定線芯或參數不符')
    return spans_from_controls(knots,control)

from spline_spans import spans_from_controls

from clearance import split,bounds,dot,pair_gap,candidates,gaps

def require_no_solid_overlap(core,jacket,name):
    from backend import BRepAlgoAPI_Common,BRepCheck_Analyzer,TopAbs_SOLID
    try:
        common=BRepAlgoAPI_Common(core,jacket)
        require(common.IsDone(),'布林交集未完成')
        shape=common.Shape()
        require(not shape.IsNull() and BRepCheck_Analyzer(shape).IsValid(),'交集形狀不可靠')
        props=GProp_GProps()
        for solid in parts(shape,TopAbs_SOLID):
            BRepGProp.VolumeProperties_s(solid,props)
        volume=abs(float(props.Mass()))
        require(math.isfinite(volume),'交集體積無效')
    except Exception as exc:
        raise ValueError(f'{name} 芯線與外被交集無法確認：{exc}') from exc
    # Cut-face contact is expected. Numerical dust below 1e-7 cubic mm is not a penetration.
    require(volume<=1.e-7,f'{name} 芯線與外被實體相交 {volume:.6g} mm³')


def verify(bodies,layout):
    ends=layout.ends
    IDS,CORES=wire_roles(layout.inputs),core_keys(layout.inputs)
    planes=[(np.array(p['center']),np.array(p['exit'])) for p in ends]
    cut_axes=[turn.normal if turn else planes[i][1] for i,turn in enumerate(layout.turns)]
    guide_error=0.
    require(set(bodies)==set(IDS),'STEP 實體識別錯誤')
    wires={}
    caps_fit={}
    actual={key:[] for key in CORES}
    fold_cores={}
    for name in IDS:
        s=bodies[name]
        caps,tubes=[],[]
        for f in parts(s,TopAbs_FACE):
            face=TopoDS.Face_s(f)
            surf=BRepAdaptor_Surface(face)
            if surf.GetType()==GeomAbs_Plane:
                props=GProp_GProps()
                BRepGProp.SurfaceProperties_s(face,props,1.e-9)
                direction=np.array(surf.Plane().Axis().Direction().Coord())
                if face.Orientation()==TopAbs_REVERSED:direction=-direction
                caps.append((props.CentreOfMass().Coord(),props.Mass(),direction))
            elif surf.GetType()==GeomAbs_BSplineSurface:tubes.append(surf.BSpline())
            else:raise ValueError('未預期的曲面')
        require(len(caps)==2 and len(tubes)==1,'實心輕量外形應只有一個管面及兩個端面')
        knots,expected=layout.geometry[name]
        caps.sort(key=lambda cap:np.linalg.norm(np.asarray(cap[0])-expected[0,0]))
        positions,areas,normals=zip(*caps)
        near(positions,expected[[0,-1],0],'端面位置不符',1.e-6)
        spans=recover(tubes[0],knots,expected)
        limits(spans,planes)
        if layout.inputs.get('flat_end')==name[:1] and name.startswith(('A.','B.')):
            e=layout.ends['AB'.index(name[0])]
            axis=np.asarray(e['exit'])
            root=spans[:17]
            high=((root[:,:,0]-e['center'])@axis+np.linalg.norm(root[:,:,1:]@axis,axis=-1)).max()
            near(high,2.,'回讀水平端局部外包不符',1.e-6)
        if layout.inputs.get('boxes'):
            from routing import intersects
            for ctrl in spans:
                # A convex bound on the recovered cross sections, including all interior points.
                pad=layout.inputs.get('space',1.)+np.linalg.svd(ctrl[:,1:],compute_uv=False).max()
                for lo,hi in layout.inputs['boxes']:
                    require(not intersects(ctrl[:,0],np.array(lo)-pad,np.array(hi)+pad),'回讀實體與避障外框間距不足')
        if name=='Jacket':
            # Compare the line shown before build with diametrically opposite
            # points on the actual re-imported STEP tube at matching arc stations.
            preview_path=np.asarray(layout.preview()['path'])
            stations=layout.spine.s[::4]
            surface=tubes[0]
            actual_path=np.array([[surface.Value(u,float(s)).Coord() for u in (0.,2.)]
                                  for s in stations]).mean(axis=1)
            preview_error=float(np.linalg.norm(actual_path-preview_path,axis=1).max())
            require(preview_error<=.0021,'STEP 回讀中心線偏離預覽，未套用線束')
            if layout.inputs.get('via'):
                for point in layout.inputs['via']:
                    controls=layout.spine.controls[:,0]@layout.axes.T+layout.origin
                    i=np.argmin(np.linalg.norm(controls-point,axis=1))
                    t=layout.spine.knots[i]
                    j=np.searchsorted(layout.spine.grid,t,side='right')-1
                    arc=layout.spine.s[j]+layout.spine.integral(layout.spine.grid[j:j+1],np.array([t]))[0]
                    mid=np.mean([surface.Value(u,float(arc)).Coord() for u in (0.,2.)],axis=0)
                    guide_error=max(guide_error,float(np.linalg.norm(mid-point)))
                require(guide_error<=.0021,'回讀中心線偏離必經點。')
            near(normals,[-v for v in cut_axes],'外被端面朝向錯誤',2.e-6)
            near(positions,layout.cuts,'剝口位置不符',1.e-6)
            near(areas,math.pi*layout.outer**2,'外被直徑不符')
            length_check=check_axis(spans,layout.main)
            jacket_spans=spans
        else:
            side,key=name.split('.',1)
            idx='AB'.index(side)
            port=ends[idx]
            origin,axis=planes[idx]
            near(normals,[-axis,cut_axes[idx]],'芯線端面朝向錯誤',2.e-6)
            near(areas,math.pi*layout.r**2,'芯線端面面積不符')
            dist=(positions[0]-origin)@np.array(port['row'])
            pin=int(round(dist/1.25+(port['count']+1)/2))
            import ports
            near(positions[0],ports.pin(port,pin),'芯線未接到出線孔',1.e-6)
            require(pin==layout.inputs['map_'+side.lower()][CORES.index(key)],'配線錯誤')
            actual[key].append(pin)
            cut_axis=cut_axes[idx]
            near((positions[1]-layout.cuts[idx])@cut_axis,0.,'分線未終止於剝口',1.e-6)
            require(np.linalg.norm(positions[1]-layout.cuts[idx])+layout.r<layout.outer,'分線超出外被')
            axial=(spans[:,:,0]-layout.cuts[idx])@cut_axis
            reach=np.linalg.norm(spans[:,:,1:]@cut_axis,axis=-1)
            if getattr(layout.turns[idx],'fold',False):
                fold_cores[name]=(spans,layout.cuts[idx],cut_axis)
            elif (axial+reach).max()>1.e-6:
                if layout.inputs.get('path_lock'):require_no_solid_overlap(s,bodies['Jacket'],name)
                else:require(False,'芯線伸入外被')
            for _ in range(3):spans=split(spans)
            caps_fit[name]=spans[-1,-1]
            wires[name]=bounds(spans,layout)+(spans,)
    if fold_cores:
        from clearance import jacket_separation
        for key,(core,cut,axis) in fold_cores.items():
            jacket_separation(split(core),split(split(jacket_spans)),cut,axis,key)
    contact=bool(layout.inputs.get('path_lock'))
    if contact:
        from path_first import bundle
        bundle(layout.inputs,layout.cuts,caps_fit)
    pairs=gaps(wires,ends,contact)
    require(min(pairs.values())>=(0 if contact else .15),'分線間隙不足 0.15 mm')
    dimensions=[dict(length=(layout.a,layout.b)[i],cut=layout.cuts[i].tolist(),
                    cores=[dict(pin=layout.inputs['map_'+side.lower()][j],
                                length=wires[side+'.'+k][2]) for j,k in enumerate(CORES)])
                for i,side in enumerate('AB')]
    return dict(lead_dimensions=dimensions,mode='exterior' ,valid_solids=len(bodies),matched_core_ends=2*len(CORES),preview_error_mm=preview_error,
                jacket_od_mm=2*layout.outer,wire_od_mm=2*layout.r,guide_error_mm=guide_error,
                arc_check=length_check,recovered_pin_map=actual,
                housing_clearance_ok=True,min_gap_lower_mm=min(pairs.values()))
