"""Independent, transactional edits of the two exposed ends."""
from copy import deepcopy
import math
from . import ports as p

def form(inputs):
    for side in 'AB':
        tag='local'+side
        group=inputs.addGroupCommandInput(tag,side+' 端轉折與方向（選用）')
        group.isExpanded=False
        group.isVisible=False
        f=group.children
        f.addTextBoxCommandInput(tag+'Help','','相對本端出口，組立 XYZ，單位 mm。依序填轉折，每點 X,Y,Z，以分號隔開。首末切向由接頭與固定曲線決定。',4,True)
        for key,label,value in [('First','沿軸到第一轉折','15'),('Last','接回前切線距','15'),('R','端部名義圓角 R','10'),('XYZ','中間轉折 XYZ（0–4 點）','')]:
            f.addStringValueInput(tag+key,label,value)
        for key,label in [('Try20','試首段 20 mm（不改輸入）'),('Apply','套用此端'),('Cancel','取消此端預覽'),('Reset','預覽恢復此端原路')]:
            f.addBoolValueInput(tag+key,label,False,'',False)
        f.itemById(tag+'Apply').isEnabled=False

def fields(session,k):
    tag='local'+k
    f=session.inputs.itemById(tag).children.itemById
    return lambda key:f(tag+key)

def reset_fields(session,k):
    spec=session.local_specs.get(k,dict(shape=[15,15,10],xyz=[]))
    f=fields(session,k)
    for key,v in zip(('First','Last','R'),spec['shape']):f(key).value=str(v)
    f('XYZ').value='; '.join(','.join(str(v) for v in q) for q in spec['xyz'])
    f('Apply').isEnabled=False

def clear(session):
    session.local_specs={}
    session.base_path=None
    session.pending_end=None
    for k in 'AB':reset_fields(session,k)

def parse(f,anchor):
    try:
        shape=[float(f(key).value) for key in ('First','Last','R')]
        text=f('XYZ').value.replace('；',';').replace('，',',').strip()
        xyz=[[float(x) for x in point.split(',')] for point in text.split(';') if point.strip()]
    except ValueError:raise ValueError('請輸入 mm 數字；座標格式 X,Y,Z；X,Y,Z。')
    p.need(all(1<=v<=500 for v in shape[:2]) and 1<=shape[2]<=50,'轉折與切線距 1–500，圓角 1–50 mm。')
    p.need(len(xyz)<=4 and all(len(q)==3 and all(abs(v)<=500 for v in q) for q in xyz),'最多四個 XYZ 點，每點三個數字，限 ±500 mm。')
    return dict(shape=shape,xyz=xyz,anchor=anchor)

def combine(session,specs):
    if not specs:return session.base_path
    return session.calc.solve(dict(side='end_local',base=session.base_path,specs=specs,ends=session.path_ends))

def abandon(s):
    if s.pending_end:
        reset_fields(s,s.pending_end)
        s.pending_end=None

def action(s,key,app,d,summary):
    k=key[5];cmd=key[6:]
    if cmd in ('','Help'):return
    g=s.inputs.itemById
    f=fields(s,k)
    if s.pending_end and s.pending_end!=k:abandon(s)
    p.need(g('lockCurve').value and s.fixed_mode and s.base_path and not s.bare and not g('legacyArms').value,'先固定有外皮的主路徑。')
    p.need(s.flat_choice()!=k,'此端已指定水平 2 mm，不能改動。')
    s.batch_entries=None
    s.draft_fields()('draftBatch').value=False
    if cmd=='Cancel':
        reset_fields(s,k)
        s.pending_end=None
        s.path_update('redraw',app,d,summary)
        return
    s.try20=cmd=='Try20' or (cmd=='Apply' and s.pending_end==k and getattr(s,'try20',False))
    s.pending_end=k
    s.verified=None
    g('layoutExport').isEnabled=False
    s.preview_tails.clear()
    restoring=cmd=='Reset' or (cmd=='Apply' and getattr(s,'restore_side',None)==k)
    s.restore_side=k if restoring else None
    f('Apply').isEnabled=False
    prior=s.local_specs.get(k)
    field=g('strip'+k.lower())
    before=field.value
    specs=deepcopy(s.local_specs)
    try:
        pair=getattr(s,'comparison',None)
        before=pair['AB'.index(k)] if pair else float(before)
        anchor=prior['anchor'] if prior else before
        p.need(math.isfinite(before) and 14<=before<=100,'本端剝長請先設 14–100 mm。')
        if restoring:
            p.need(prior,'本端尚無已套用的局部設定。')
            del specs[k]
        else:
            specs[k]=parse(f,anchor)
            if s.try20:specs[k]['shape'][0]=20.
            specs[k]['join']=prior['join'] if prior else s.local_joins[k]
        if prior:
            fixed=s.path['runs'][k]
            p.need(before>=fixed-1.e-7,f'剝口已移入原局部彎。為保留中段，請先取消預覽，將本端剝長調到至少 {math.ceil(fixed*1000)/1000:.3f} mm。')
        candidate=combine(s,specs)
        # Preserve the jacket window by applying just this end's change in arc length.
        old_run=s.path.get('runs',{}).get(k,anchor)
        new_run=candidate.get('runs',{}).get(k,anchor)
        after=before+(new_run-old_run)
        p.need(14<=after<=100,f'接回後本端剝長 {after:.3f} mm 超出 14–100 mm，請調整轉折。')
        rq,_=s.path_entry(app,candidate=(candidate,s.path_ends))
        if pair:rq['cfg'].update(a=pair[0],b=pair[1])
        rq['cfg'][k.lower()]=after
        p.need(abs((candidate['length']-after)-(s.path['length']-before))<1e-5,'接續弧長不符，保留原稿。')
        view=s.calc.solve(dict(side='window',job=rq))
        p.need(abs(view['total']-candidate['length'])<1.e-6,'長度檢查未通過。')
        details=dict(zip('ab',view['guide_details']))
        s.draw(app,d,details,dict(path=candidate['path'],via=[]),{})
        if cmd!='Apply':
            f('Apply').isEnabled=True
            lens=[c['length'] for c in details[k.lower()]['cores']]
            summary.text=('首段試 20 mm。' if s.try20 else '')+('暫定對照，套用僅改形狀，剝長輸入保留。' if pair else '套用將同步確認此端新剝長。')+('靜態試畫，禁止製造。' if g('layoutMode').value else '')+k+' 端'+('恢復原路' if restoring else '局部')+f'預覽，未套用。剝長 {before:.3f} → {after:.3f} mm，六芯長差 {max(lens)-min(lens):.3f} mm。中段及另一端不移。按套用確認；改其他設定會取消預覽。'
            return
        if pair:
            _,refs=s.path_entry(app)
        s.local_specs=specs;s.path=candidate
        if pair:
            cuts=(rq['cfg']['a'],rq['cfg']['b'])
            s.last_window=(s.preview_key(rq,refs),cuts)
        else:field.value=repr(after)
        s.pending_end=None
        reset_fields(s,k)
        s.draft_dirty=True
        s.draft_fields()('draftStatus').text=k+' 端已套用，未存。更新後請重排。'
        s.path_update('redraw',app,d,summary)
    except Exception as exc:
        s.draw(app,d,{},dict(path=s.path['path'],via=[]),{})
        summary.text=k+' 端未套用，原稿保留。'+str(exc)+' 請修改此端或按取消。'
