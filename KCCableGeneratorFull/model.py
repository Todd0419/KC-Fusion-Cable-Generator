"""Fusion adapter. All dimensions crossing the boundary use millimetres."""
import json,math
import adsk.core as C
import adsk.fusion as F
from . import ports as p, rim, diagnostics as diag
from .ports import need

COLORS=dict(zip(p.IDS,p.default_colors('28-3P')*2+('30353D',)))
COLORS.update(dict.fromkeys(p.COVERS,'E8DFC5'))
def attr(obj,name,group=p.GROUP):
    a=obj.attributes.itemByName(group,name)
    return a.value if a else ''
def tag(obj,name,value):
    need(obj.attributes.add(p.GROUP,name,value) and attr(obj,name)==value,'無法寫入 '+name)
def xyz(pt):
    return [v*10 for v in (pt.x,pt.y,pt.z)]
def ready(app,doc):
    diag.require(doc and doc.isValid and app.activeDocument==doc,'REF01','目標文件已切換，已取消')
    d=F.Design.cast(app.activeProduct)
    diag.require(d and d.parentDocument==doc,'DOC01','請開啟組立設計副本')
    diag.require(d.designIntent==F.DesignIntentTypes.HybridDesignIntentType and d.designType==F.DesignTypes.ParametricDesignType,
         'DOC01','請使用有設計歷程的混合設計（Hybrid）副本')
    diag.require(d.activeComponent==d.rootComponent,'DOC02','請先啟用根元件')
    pos,count=d.timeline.markerPosition,d.timeline.count
    diag.require(pos==count,'DOC02',f'時間軸未到末端（目前 {pos}／{count}）；請按左下角「移到末端」。')
    diag.require(not d.snapshots.hasPendingSnapshot,'DOC02','有尚未確認的元件移動；到上方「位置」選捕捉或還原。')
    return d
def as_occ(entity):
    occ=F.Occurrence.cast(entity)
    if not occ:
        body=F.BRepBody.cast(entity)
        if body and body.isValid:
            context=body.assemblyContext
            if not context or context.bRepBodies.count!=1:return body
            occ=context
    need(occ and occ.isValid,'請直接選取接頭元件或其外殼實體')
    return occ

def face_ref(entity):
    # Legacy occurrences and bodies retain their original string tokens.
    if not hasattr(entity,'pointOnFace'):return entity.entityToken
    occ=entity.assemblyContext
    return dict(face=entity.entityToken,context=occ.entityToken if occ else None)

def endpoint(occ):
    if hasattr(occ,'pointOnFace'):
        return rim.locate(occ)[1]
    # Body proxies on a root-context occurrence already include all ancestor transforms.
    need(occ.isValid,'接頭已失效')
    b=F.BRepBody.cast(occ)
    if not b:
        need(occ.bRepBodies.count==1,'請點選單一 Generic 外殼實體')
        b=occ.bRepBodies.item(0)
    need(b.isValid and b.isSolid,'接頭須為有效實體')
    faces=[]
    for f in b.faces:
        if f.loops.count-1 not in p.VOLUME:continue
        holes=[]
        for loop in f.loops:
            if not loop.isOuter:
                holes.append(p.clean([xyz(v.geometry) for edge in loop.edges
                    for v in (edge.startVertex,edge.endVertex) if v]))
        faces.append(holes)
    port=p.detect(b.volume*1000,faces)
    info=attr(occ.component,'definition',p.CM) if F.Occurrence.cast(occ) else ''
    if info:
        data=json.loads(info)
        need(data.get('part')==port['part'] and data.get('units')=='mm','接頭註記與實體不符')
        def apply(pt):
            v=C.Point3D.create(*(a/10 for a in pt))
            need(v.transformBy(occ.transform2),'接頭變換失敗')
            return xyz(v)
        for i in range(1,port['count']+1):
            need(math.dist(apply(data['pins'][str(i)]),p.pin(port,i))<.004,'接頭註記的腳位或方向與模型不符')
    return port
def pair(occs):
    need(len(occs)==2 and occs[0]!=occs[1],'兩端請選不同的接頭')
    ends=[endpoint(o) for o in occs]
    p.roles(ends)
    need(math.dist(ends[0]['center'],ends[1]['center'])>.01,'兩端重疊，請點選不同接頭')
    return ends
def unique(d,token):
    objs=list(d.findEntityByToken(token))
    need(len(objs)==1 and objs[0].isValid,'找不到唯一原參照，請確認接頭仍存在且頂面未被分割')
    return objs[0]
def resolve(d,token):
    if isinstance(token,dict):
        face=F.BRepFace.cast(unique(d,token['face']))
        need(face,'原頂面已失效')
        ctx=F.Occurrence.cast(unique(d,token['context'])) if token['context'] else None
        if token['context']:
            need(ctx,'原板件實例已失效')
            if not face.assemblyContext:
                face=face.createForAssemblyContext(ctx)
        need(face and face.isValid and face.assemblyContext==ctx and
             (ctx or face.body.parentComponent==d.rootComponent),'無法確認板端頂面的組立座標')
        return face
    return as_occ(unique(d,token))

def obstacle_boxes(d,refs):
    result=[]
    for token,context in refs:
        body=F.BRepBody.cast(unique(d,token))
        ctx=F.Occurrence.cast(unique(d,context)) if context else None
        need(body and body.isSolid and (ctx or not context),'避障實體已失效，請重新選取或清除。')
        if ctx and not body.assemblyContext:body=body.createForAssemblyContext(ctx)
        need(body and body.assemblyContext==ctx and (ctx or body.parentComponent==d.rootComponent),
             '避障實體所屬組立已變動。')
        box=body.boundingBox
        result.append([[round(v,6) for v in xyz(pt)] for pt in (box.minPoint,box.maxPoint)])
    return result

def cable(d,o):
    need(o and o.isValid and not o.isReferencedComponent and attr(o,'cable'),'僅可重建本版建立的內部線束')
    comp=o.component
    need(d.rootComponent.allOccurrencesByComponent(comp).count==1,'線束元件有多個實例，無法安全更新')
    items=list(comp.features.baseFeatures)
    rec=json.loads(attr(o,'cable'))
    keys=p.roles(rec['ends'],rec['cfg'])
    need(len(items)==1 and attr(items[0],'role')=='exterior' and
         items[0].healthState==F.FeatureHealthStates.HealthyFeatureHealthState and
         items[0].bodies.count==comp.bRepBodies.count==len(keys),'線束特徵已改變或狀態異常')
    feature=items[0]
    bodies={attr(body,'role'):body for body in feature.bodies}
    need(set(bodies)==set(keys),'輕量線束實體標記遺失或重複')
    return feature,bodies

def existing(d,o):
    refs=cable(d,o)
    rec=json.loads(attr(o,'cable'))
    endpoints=[resolve(d,t) for t in rec['tokens']]
    ends=pair(endpoints)
    need([v['part'] for v in ends]==rec['parts'],'原接頭料號已改變，請重新指定配線')
    need(p.roles(ends)==p.roles(rec['ends']),'原接頭定位方式已改變')
    return rec,endpoints,ends,refs

def edit_target(d,entity):
    occ=F.Occurrence.cast(entity)
    if not occ:
        body=F.BRepBody.cast(entity)
        occ=body.assemblyContext if body and body.isValid else None
    need(occ and occ.isValid and not occ.assemblyContext and occ in d.rootComponent.occurrences,
         '請選根組立內的輕量線束元件或其中一個實體')
    rec,items,ends,refs=existing(d,occ)
    need(not rec['cfg'].get('path_lock'),'鎖定路徑試作尚未支援重編。請保留原線束。')
    return dict(occ=occ,prior=attr(occ,'cable'),ends=ends,cfg=rec['cfg'],
                items=items,refs=refs,rec=rec,pose=list(occ.transform2.asArray()))

def edited(d,selection,snapshot,cfg):
    need(snapshot,'請先選取一條既有線束')
    need('layout_r' not in snapshot['rec']['cfg'],'靜態試畫不可作正式重編，請從草稿調整。')
    current=edit_target(d,selection)
    need(current['occ']==snapshot['occ'] and current['prior']==snapshot['prior'] and
         current['refs']==snapshot['refs'] and current['items']==snapshot['items'] and
         current['pose']==snapshot['pose'] and p.close(current['ends'],snapshot['ends']),
         '線束或接頭在預覽期間已變動，請重新選取')
    occ=current['occ']
    rec,items,ends=current['rec'],current['items'],current['ends']
    same_pose=p.close(ends,rec['ends']) and current['pose']==rec['placement']
    if same_pose and p.same_settings(cfg,rec['cfg']):return None
    entry=record(items,ends,cfg,occ,current['refs'],rec)
    def geometry(data):return {k:v for k,v in data.items() if k not in ('label','palette','jacket')}
    if same_pose and p.same_settings(geometry(cfg),geometry(rec['cfg'])):entry['style_only']=True
    return entry

def linked(d,o):
    rec,endpoints,ends,refs=existing(d,o)
    need('layout_r' not in rec['cfg'],'靜態試畫不可轉為正式束。請由試畫草稿另外建立。')
    # Even if endpoints are unchanged the harness itself may have been moved.
    cfg=dict(rec['cfg'])
    if cfg.get('avoid'):cfg['boxes']=obstacle_boxes(d,cfg['avoid'])
    if cfg==rec['cfg'] and p.close(ends,rec['ends']) and list(o.transform2.asArray())==rec['placement']:
        return None
    return record(endpoints,ends,cfg,o,refs,rec)
def record(occs,ends,cfg,old=None,refs=None,prior=None):
    gap,minimum=p.validate(cfg,ends)
    need(not cfg['total'] or cfg['total']>=minimum-1e-7,
         f"線長不足。依兩剝口直距至少需 {minimum:.3f} mm。")
    return dict(request=p.route_request(ends,cfg,prior),tokens=[face_ref(o) for o in occs],sources=list(occs),
                old=old.entityToken if old else None,prior=attr(old,'cable') if old else '',
                refs=refs,prior_pose=list(old.transform2.asArray()) if old else None)
def comparison_label(d,label):
    used={o.component.name for o in d.rootComponent.occurrences}
    i=1
    while f'比較 {i}｜{label}' in used:i+=1
    return f'比較 {i}｜{label}'

def check_sources(d,j):
    cfg=j['request']['cfg']
    if cfg.get('avoid'):
        need(obstacle_boxes(d,cfg['avoid'])==cfg['boxes'],'避障實體已移動，請重新預覽。')
    sources=[resolve(d,t) for t in j['tokens']]
    current=pair(sources)
    need(p.close(current,j['request']['ends']),'接頭已移動，請重試')
    need(sources==j['sources'],'等待期間接頭或板端參照已變動')

def check(d,j):
    check_sources(d,j)
    if j['old']:
        o=resolve(d,j['old'])
        need(attr(o,'cable')==j['prior'],'等待期間線束已更新')
        need(list(o.transform2.asArray())==j['prior_pose'],'等待期間線束已移動')
        need(cable(d,o)==j['refs'],'等待期間原線束特徵或實體參照已變動')
        return o

def identify(body,report):
    need(body and body.isValid and body.isSolid,'載入的 STEP 實體無效')
    faces=[]
    for face in body.faces:
        area=face.area*100
        if .10<area<54.0:faces.append((xyz(face.centroid),area))
    return p.identify(faces,report)

def changed_roles(entry):
    """Keep existing leads only if they are independent of the changed jacket."""
    req=entry['request']
    keys=set(p.roles(req['ends'],req['cfg']))
    if not entry['old']:return keys
    saved=json.loads(entry['prior'])
    if entry['prior_pose']!=saved['placement']:return keys
    need(p.wire_roles(req['cfg'])==p.wire_roles(saved['cfg']),'芯數變更請另生成線束，不覆蓋原件。')
    cfg,old=req['cfg'],saved['cfg']
    for i,side in enumerate('ab'):
        if saved['ends'][i]!=req['ends'][i]:continue
        keys.discard(p.COVERS[i])
        if any(x.get('shortest') or x.get('lead_turns') for x in (old,cfg)):continue
        if all(cfg.get(k)==old.get(k) for k in (side,'map_'+side,'wire')) and (
                old.get('lead_guides',{}).get(side)==cfg.get('lead_guides',{}).get(side)):
            keys.difference_update(side.upper()+'.'+core for core in p.core_keys(cfg))
    return keys

def stage(app,source,path,report,wanted=None):
    ready(app,source)
    mgr=app.importManager
    opts=mgr.createSTEPImportOptions(str(path))
    need(opts,'建立 STEP 匯入選項失敗')
    tmp=mgr.importToNewDocument(opts)
    need(tmp and tmp!=source,'無法另開暫存 STEP')
    try:
        need(tmp.isActive or tmp.activate(),'無法啟用暫存匯入')
        d=F.Design.cast(app.activeProduct)
        need(d and d.parentDocument==tmp,'匯入文件不符')
        root=d.rootComponent
        bodies=list(root.bRepBodies)
        for occ in root.allOccurrences:bodies.extend(occ.bRepBodies)
        expected=p.roles(report['request']['ends'],report['request']['cfg'])
        need(len(bodies)==len(expected),'輕量線束或外殼數量不符')
        if wanted is None:wanted=set(expected)
        solids={}
        seen=set()
        for b in bodies:
            k=identify(b,report)
            seen.add(k)
            if k in wanted:
                copy=F.TemporaryBRepManager.get().copy(b)
                need(copy and identify(copy,report)==k,'複製線束實體失敗')
                solids[k]=copy
        need(seen==set(expected) and set(solids)==wanted,'匯入實體重複或遺漏')
        return solids
    finally:
        need(tmp.close(False),'無法關閉本次 STEP 暫存文件')
        need(source.isValid and (source.isActive or source.activate()),'無法回到目標文件')

def make(comp,solids):
    f=comp.features.baseFeatures.add()
    need(f,'無法建立基礎特徵')
    f.name='CB Lite'
    tag(f,'role','exterior')
    need(f.startEdit(),'開始編輯失敗')
    try:
        for k,solid in solids.items():
            b=comp.bRepBodies.add(solid,f)
            need(b and b.isSolid,'建立實體失敗 '+k)
            b.name=k
    finally:need(f.finishEdit(),'結束編輯失敗')
    return f

def replace(d,f,solids):
    # Fusion maps the result bodies to source bodies by index. Capture the mapping
    # at the feature, then edit only the changed roles in one timeline roll.
    need(f.timelineObject.rollTo(False),'無法定位基礎特徵')
    try:
        keys=[attr(b,'role') for b in f.bodies]
        need(solids and len(keys)==len(set(keys)) and set(solids)<=set(keys),'線束順序無法確認')
        need(f.startEdit(),'開始編輯失敗')
        try:
            sources=list(f.bodies)
            need(len(sources)==len(keys),'來源實體數量不符')
            for source,key in zip(sources,keys):
                if key not in solids:continue
                need(f.updateBody(source,solids[key]),'更新來源實體失敗 '+key)
        finally:need(f.finishEdit(),'結束編輯失敗')
    finally:need(d.timeline.moveToEnd(),'時間軸復原失敗')

def color(cfg,k):
    if k=='Jacket':return cfg.get('jacket',COLORS[k])
    if k in p.COVERS:return COLORS[k]
    keys=p.core_keys(cfg)
    side,sep,key=k.partition('.')
    need(sep and side in ('A','B') and key in keys,'未知線束實體角色：'+k)
    palette=p.core_colors(cfg)
    need(len(palette)>=len(keys),'線束芯數與配色不符。')
    return palette[keys.index(key)]

def paint(d,k,body,cfg):
    rgb=color(cfg,k)
    name='CB Lite '+rgb
    look=d.appearances.itemByName(name)
    if not look:
        look=d.appearances.add(name)
        need(look,'建立外觀失敗')
        look.color=C.Color.create(*bytes.fromhex(rgb),255)
    body.appearance=look

def apply(d,j):
    occ=check(d,j)
    cfg=j['request']['cfg']
    prior=json.loads(j['prior']) if j['prior'] else None
    title={'26-3P':'CB Lite 3P-26AWG ','custom':'CB Lite 6C ','28-6P':'CB Lite 6P-28AWG 10C '}.get(cfg.get('cable_type'),'CB Lite 3P-28AWG ')
    label=cfg.get('label') or title+ ' - '.join(o['part'].split('-')[1] for o in j['request']['ends'])
    if 'layout_r' in cfg:
        need(not occ and j.get('static_only'),'試畫不得覆蓋既有束。')
        if cfg.get('flat_end'):label=cfg['flat_end']+' 水平2mm 未驗殼體 '+label
        if cfg.get('fit5'):label='外皮貼模 R5 '+label
        if cfg.get('kc_sample'):label='KC 樣品假設 '+label
        label=f"[STATIC ONLY 非製造 R{cfg['layout_r']:g}] "+label
    if j.get('comparison'):
        need(not occ,'比較線束不可覆蓋既有線束。')
        label=comparison_label(d,label)
    elif prior and prior.get('comparison'):
        label=occ.component.name if cfg.get('label')==prior['cfg'].get('label') else '比較｜'+label
    refs=[]
    if occ:
        f,bodies=cable(d,occ)
        if prior['cfg'].get('label')!=cfg.get('label') or prior['cfg'].get('cable_type')!=cfg.get('cable_type'):occ.component.name=label
        for k,b in bodies.items():
            if color(cfg,k)!=color(prior['cfg'],k):paint(d,k,b,cfg)
        if j.get('style_only'):
            prior['cfg']=cfg
            if prior.get('comparison'):prior['comparison_name']=occ.component.name
            tag(occ,'cable',json.dumps(prior,separators=(',',':')))
            return occ
        refs=[(obj.entityToken,obj) for obj in (f,*bodies.values())]
        inv=occ.transform2
        need(inv.invert(),'線束位置無法反算')
        wanted=changed_roles(j)
        need(wanted<=set(j['solids']),'更新實體缺漏。')
        updates={k:j['solids'][k] for k in wanted}
        for solid in updates.values():
            need(F.TemporaryBRepManager.get().transform(solid,inv),'實體局部座標轉換失敗')
        replace(d,f,updates)
    else:
        with diag.phase("APP11"):
            occ=d.rootComponent.occurrences.addNewComponent(C.Matrix3D.create())
        need(occ,'線束元件建立失敗')
        occ.component.name=label
        with diag.phase('APP12'):
            f=make(occ.component,j['solids'])
        d.activateRootComponent()
        for body in f.bodies:
            key=identify(body,j['report'])
            tag(body,'role',key)
            body.name=key
            paint(d,key,body,cfg)
    # Exiting the base feature and restoring the marker recomputes dependencies.
    # Do not request computeAll on the surrounding assembly.
    for token,obj in refs:
        need(obj.isValid and obj in d.findEntityByToken(token),'原線束參照失效，要求中止交易')
    check(d,j)
    roles=set()
    for body in occ.bRepBodies:
        key=identify(body,j['report'])
        need(key==attr(body.nativeObject or body,'role'),'分線角色與端點不一致')
        roles.add(key)
    need(roles==set(p.roles(j['request']['ends'],j['request']['cfg'])),'回讀線束端點與接頭位置不符')
    rec=dict(tokens=j['tokens'],parts=[v['part'] for v in j['request']['ends']],cfg=j['request']['cfg'],
             ends=j['request']['ends'],placement=list(occ.transform2.asArray()),actual_total_mm=j['report']['total'])
    if j.get('comparison') or (prior and prior.get('comparison')):
        rec.update(comparison=True,comparison_name=occ.component.name)
    if j['report'].get('lead_dimensions'):rec['lead_dimensions']=j['report']['lead_dimensions']
    if j['report'].get('centerline'):
        rec['overview']=[[round(x,3) for x in pt] for pt in j['report']['centerline'][::4]]
        if j['report'].get('leads'):
            rec['angles']=j['report']['angles']
            rec['leads']=[[[round(v,3) for v in q] for q in (lead[::3] if len(lead)>2 else lead)]
                          for lead in j['report']['leads']]
    p.remember_bends(rec,j['request'],prior)
    from . import geometry_record
    comp=occ.component
    packet=geometry_record.copy_record(rec)
    tag(comp,geometry_record.KEY,json.dumps(packet,separators=(',',':'),allow_nan=False))
    tag(occ,'cable',json.dumps(rec,separators=(',',':')))
    cable(d,occ)
    return occ
