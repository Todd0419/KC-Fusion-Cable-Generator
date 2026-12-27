"""Independent tail previews and one commit for the full harness."""
import math
from copy import deepcopy
from . import compare_overlay
from . import tails42,draft_book,smooth,end_editor,support47,wiring_data
import adsk.core as C
from . import cut_guides as cuts, diagnostics as diag, model as m, options, ports as p
from .line_preview import Calculator,check_built

COLORS={'a':(235,150,50),'b':(245,198,95)}
POINT_COUNTS=range(5)
def point_picker(key):
    return bool(key and key.startswith(('draftPick','segment43')))
def waypoint_axis(key):
    if key and len(key)==12 and key.startswith('draftPoint') and key[10] in '1234' and key[-1] in 'XYZ':
        return int(key[10])+1,'XYZ'.index(key[-1])
    return None

SKIP={'seamExtend20','routeTab17','reviewTab17','finishTab17','routeHelp17','reviewHelp17','finishHelp17','copyStatus47','smoothInfo47A','smoothInfo47B','radiusInfo46A','radiusInfo46B','bendInfo45A','bendInfo45B','stationGroup','stationText','cableInfo','summary','cutHelp','cutReport','viaHelp','viaPick','pointXYZ'}

def export_bare(job,preview):
    import tempfile,subprocess,os,json,uuid
    from pathlib import Path
    from .line_preview import python_executable
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        (d/'job.json').write_text(json.dumps(job,allow_nan=False),encoding='utf8')
        proc=subprocess.run([str(python_executable()),'-I','-B','-X','utf8',str(p.HOME/'engine'/'bare.py'),folder],
                            stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW,timeout=90)
        p.need(proc.returncode==0,proc.stderr.decode('utf8',errors='replace')[-280:])
        p.need(json.loads((d/'result.json').read_text(encoding='utf8'))==preview,'全散線回讀和預覽不一致。')
        root=Path.home()/'Documents'/'HarnessLite-Illustrations'
        root.mkdir(parents=True,exist_ok=True)
        out=root/(('SleeveDemo-' if 'sleeve' in preview else 'BareDemo-')+uuid.uuid4().hex[:10]+'.step')
        with out.open('xb') as f:f.write((d/'BareDemo.step').read_bytes())
        return str(out)

def cut_fields(inputs):
    basic=inputs.itemById('cutGuides').children.itemById
    advanced=inputs.itemById('endAdvanced').children.itemById
    def field(key):
        value=basic(key)
        return advanced(key) if value is None else value
    return field

def mapped_pins(field,side,end):
    pins=p.parse_map(field('map_'+side).value)
    return [end['count']+1-i for i in pins] if field('reverse_'+side).value else pins


def seam_error(exc):
    if not isinstance(exc,IndexError):return '順線未完成。'+str(exc)
    # Include a code location, never full local paths or CAD metadata.
    from traceback import extract_tb
    code=' → '.join(f'{f.name}:{f.lineno}' for f in extract_tb(exc.__traceback__)[-3:])
    return f'順線未完成｜預覽索引錯誤。原路徑保留。診斷：{code}'

def cable_key(inputs):
    field=inputs.itemById('cableType')
    p.need(field.selectedItem is not None,'請選線材型式。')
    return tuple(p.CABLES)[field.selectedItem.index]

def cable_controls(inputs,changed):
    key=cable_key(inputs)
    spec=p.CABLES[key]
    f=inputs.itemById('custom').children.itemById
    for name in ('wire','od'):
        w=f(name)
        if changed and spec['awg']:
            w.value=str(spec[name])
        w.isEnabled=key=='custom'
        w.isVisible=True
    info=inputs.itemById('cableInfo')
    if key=='custom':info.text='自訂六芯，外徑見進階。單芯與外被 R 為模型試算值。'
    else:
        info.text=f"含絕緣芯徑 {spec['wire']:.2f}、外被 {spec['od']:.2f} mm。"+(
            '單芯與外被 R 為模型試算值，非原廠保證。' if spec['cores']==6 else '12 芯實接 10 芯，淺藍／粉兩端齊剝口剪除，不畫尾巴。僅固定路徑。')
    if key in p.ROUTE_R_PROFILES:
        rr,jr,status=p.ROUTE_R_PROFILES[key]
        info.text=f"一般走線預設中心 R：散線 {rr:g}、外被 {jr:g} mm（{status}，靜態 CAD）。"
    return p.check_cable(key)

from . import end_tune55

class RoutePages:
    """Keep field IDs stable while placing their controls on native Fusion tabs."""
    shared={'flowStatus','summary','copyIssue47','copyStatus47'}
    review={'seamNear39','seamTry50','seamUse50','seamCancel50','seamUndo50','reviewBack17','reviewNext17','reviewHelp17','seamExtend20','seamDraft20','editAdopt28','editRoute28'}
    finish={'preset'+k for k in 'ab'}|{'strip'+k for k in 'ab'}|{
        'finishHelp17','finishBack17','editFinish28','stationGroup','slackTest','acceptCuts',
        'flowRestore','flowEnds','layoutExport','bareStep','localA','localB','flowSide','flowNext','flowRoute'}
    def __init__(self,root):
        self.root=root
        self.tabs=[root.addTabCommandInput(key,label) for key,label in (
            ('routeTab17','① 畫路徑'),('reviewTab17','② 順線比較'),('finishTab17','③ 剝長與生成'),('wiringTab','④ 配線與料件'))]
        self.pages=[t.children for t in self.tabs]
        self.fields={t.id:t for t in self.tabs}
    def itemById(self,key):
        return self.fields.get(key)
    def __getattr__(self,name):
        if not name.startswith('add'):return getattr(self.root,name)
        def add(key,*args):
            parent=self.root if key in self.shared else self.pages[3 if key in ('endAdvanced','wiringHelp','wiringA','wiringB','wiringStatus','wiringExport','wiringParts','wiringAssembly') else 1 if key in self.review else 2 if key in self.finish else 0]
            value=getattr(parent,name)(key,*args)
            self.fields[key]=value
            return value
        return add

def form(native):
    inputs=RoutePages(native)
    inputs.addTextBoxCommandInput('flowStatus','','① 主路徑｜選 A、B 板座',2,True)
    inputs.addTextBoxCommandInput('summary','預覽',
        '選 A、B 板座後自動顯示草稿。拖點後固定主路徑。',3,True)
    inputs.addBoolValueInput('copyIssue47','複製參數與問題',False,'',False)
    inputs.addTextBoxCommandInput('copyStatus47','','',1,True).isVisible=False
    for key,label in [('done43A','A 完成｜固定出線'),('edit43A','重編 A 出線'),
                      ('done43B','B 完成｜固定出線'),('edit43B','重編 B 出線'),
                      ('join42','只預覽原路徑'),('use43','採用預覽 → 調剝長'),('reopen43','返回出線／中段（保留目前出線設定）')]:
        inputs.addBoolValueInput(key,label,False,'',False).isVisible=False
    end_tune55.form(inputs,C)
    shelf=inputs.addGroupCommandInput('draftShelf','草稿與路徑比較')
    shelf.isExpanded=False
    shelf.children.addStringValueInput('draftName','草稿名稱','')
    shelf.children.addDropDownCommandInput('draftList','已存草稿',C.DropDownStyles.TextListDropDownStyle)
    for k,label in [('draftRefresh','更新草稿清單'),('draftLoad','載入所選草稿'),
                    ('draftSave','另存／更新草稿'),('draftCompare','顯示／隱藏所選鎖定線（粉紅）'),('draftQueue','加入待生成（須完整預覽）')]:
        shelf.children.addBoolValueInput(k,label,False,'',False)
    shelf.children.addBoolValueInput('draftBatch','生成所有已排入的草稿',True,'',False)
    shelf.children.addTextBoxCommandInput('draftStatus','','草稿保留走線。可重開或比較既有路徑。',3,True)
    menu=inputs.addDropDownCommandInput('cableType','SD-SB/2103 線材',C.DropDownStyles.TextListDropDownStyle)
    for key,spec in p.CABLES.items():menu.listItems.add(spec['title'],key=='28-3P','')
    inputs.addTextBoxCommandInput('cableInfo','','',2,True)
    g=inputs.addGroupCommandInput('endStage','選兩端板座')
    g.isExpanded=True
    basic=g.children
    for k in 'ab':
        sel=basic.addSelectionInput('end'+k.upper(),k.upper()+' 板座',m.rim.HELP)
        sel.isUseCurrentSelections=False
        p.need(sel.addSelectionFilter('PlanarFaces') and sel.setSelectionLimits(0,1),'無法建立板座選取')
    for key,title in [('cancelSwap','取消換接頭，繼續編輯'),('saveSwap','按草稿名稱儲存後換接頭'),('discardSwap','捨棄未存變更並換接頭')]:
        inputs.addBoolValueInput(key,title,False,'',False).isVisible=False
    inputs.addBoolValueInput('replaceBoards','換接頭（重選兩端）',False,'',False).isVisible=False
    tools=inputs.addDropDownCommandInput('flowTools','其他工具',C.DropDownStyles.TextListDropDownStyle)
    for i,name in enumerate(('一般走線','線材、孔位與限制','緊彎試畫','舊版分段／全剝','實測對照與試片')):
        tools.listItems.add(name,i==0,'')
    inputs.addBoolValueInput('legacyArms','備用：A／B 分段畫線',True,'',False)
    turns=inputs.addGroupCommandInput('turnPanel','首彎方向（選用）')
    turns.isExpanded=False
    turns.isVisible=False
    tf=turns.children
    which=tf.addDropDownCommandInput('turnEnd','端別',C.DropDownStyles.TextListDropDownStyle)
    for k in 'AB':which.listItems.add(k+' 端',k=='A','')
    direction=tf.addDropDownCommandInput('turnDir','接頭局部方向',C.DropDownStyles.TextListDropDownStyle)
    for i,v in enumerate(('點視圖頂點或選方向','右（孔號增加）','左（孔號減少）','上（出線軸 × 右）','下')):
        direction.listItems.add(v,i==0,'')
    pick=tf.addSelectionInput('turnPick','點方向','點任一模型頂點，取相對首彎的最近四向')
    pick.isUseCurrentSelections=False
    p.need(pick.addSelectionFilter('Vertices') and pick.setSelectionLimits(0,1),'無法加入方向選取。')
    for name,title in [('turnYes','採用首彎點'),('turnNo','取消首彎預覽')]:
        tf.addBoolValueInput(name,title,False,'',False)
    tails42.create(inputs,C)
    panel=inputs.addGroupCommandInput('draftPanel','調整主路徑')
    panel.isExpanded=True
    panel.isVisible=False
    draft=panel.children
    for n in POINT_COUNTS:
        # Build each topology once. Never clear/delete native menu items in
        # inputChanged; switching topology only changes visibility.
        names=['A 出線頭',*(f'中間點 {i+1}' for i in range(n)),'B 出線頭']
        seg=draft.addDropDownCommandInput(f'segment43{n}','插點線段（黃線）',C.DropDownStyles.TextListDropDownStyle)
        seg.isVisible=False
        for i,(a,b) in enumerate(zip(names,names[1:])):
            seg.listItems.add(f'{i+1}｜{a} → {b}',i==0,'')
        menu=draft.addDropDownCommandInput(f'draftPick{n}','移動控制點',C.DropDownStyles.TextListDropDownStyle)
        menu.isVisible=False
        for i,title in enumerate(['橘 A 端轉折','藍 B 端轉折',*(f'中間點 {i+1}' for i in range(n))]):
            menu.listItems.add(title,i==0,'')
    draft.addBoolValueInput('insert43','在黃色線段插入中間點',False,'',False)
    loc=draft.addDropDownCommandInput('editLocation29','這一段的落點',C.DropDownStyles.TextListDropDownStyle)
    for i,label in enumerate(('靠 A（¼）','中央（½）','靠 B（¾）')):loc.listItems.add(label,i==1,'')
    loc.isVisible=False
    draft.addBoolValueInput('insertOnRoute29','在建議曲線上放拖點',False,'',False).isVisible=False
    draft.addBoolValueInput('restoreVia48','恢復順線前的中間點',False,'',False).isVisible=False
    handles=[('draftU','沿接頭軸直出',2.4,0.)]
    handles.extend((f'draftPoint{n}{axis}',f'中間點 {n}｜相對 A 出口 {axis}',0.,-1000.)
                   for n in range(1,5) for axis in 'XYZ')
    for ident,label,value,lower in handles:
        handle=draft.addDistanceValueCommandInput(ident,label,C.ValueInput.createByReal(value))
        handle.minimumValue=lower
        handle.maximumValue=1000.
        handle.isVisible=False
        handle.isEnabled=False
    for id,label in [('draftInsert','在後段加點'),('draftDelete','刪除中間點'),('draftUndo','草稿回上一步')]:
        draft.addBoolValueInput(id,label,False,'',False)
    inputs.addTextBoxCommandInput('routeHelp17','','選 A、B 接頭、拖尾端，或插入與移動中間點。畫好可直接預覽順線，小彎不用先修。',2,True)
    inputs.addBoolValueInput('quickSeam17','畫好了 → 預覽順線',False,'',False).isVisible=False
    inputs.addStringValueInput('smoothLocks','指定必經點（選填編號，如 1,3）','')
    for sid,title in [('smoothTry','順一下路徑（預覽）'),('smoothApply','套用順線'),('smoothCancel','取消順線')]:
        draft.addBoolValueInput(sid,title,False,'',False)
        draft.itemById(sid).isVisible=sid=='smoothTry'
    cg=inputs.addGroupCommandInput('cutGuides','① 畫兩端骨架')
    cg.isExpanded=True
    cg.isVisible=False
    for k in 'ab':
        for axis,label,value in [('U','位置 U',24),('S','側移 S',0),('L','沿腳位 L',0)]:
            field=cg.children.addDistanceValueCommandInput('cut'+axis+k,k.upper()+' '+label,
                                                           C.ValueInput.createByReal(value/10))
            field.tooltip='沿段長度箭頭延伸，三軸微調點位。'
            field.minimumValue=-12.
            field.maximumValue=12.
            field.isVisible=False
            field.isEnabled=False
        ray=cg.children.addDistanceValueCommandInput('run'+k,k.upper()+' 沿段長度',C.ValueInput.createByReal(2.4))
        ray.minimumValue=0.;ray.maximumValue=12.
        ray.tooltip='第一段只沿板座出線軸拖長，至少 1 mm。旋轉環決定下一段，不旋轉根部。'
        ray.isVisible=False
        cg.children.addBoolValueInput('sketch'+k,k.upper()+' 逐段出線',True,'',False).isVisible=False
        for id,label in [('extend','定住末端，接下一段'),('back','回上一步'),('undo','移除最後一段'),('alignFold','對齊 U 回程')]:
            cg.children.addBoolValueInput(id+k,k.upper()+' '+label,False,'',False).isVisible=False
        cg.children.addBoolValueInput('axisFix'+k,'對正 '+k.upper()+' 第一段',False,'',False).isVisible=False
        menu=cg.children.addDropDownCommandInput('node'+k,k.upper()+' 箭頭位置',C.DropDownStyles.TextListDropDownStyle)
        menu.listItems.add('活動末端',True,'')
        for i in range(1,4):menu.listItems.add(f'轉折 {i}',False,'')
        menu.tooltip='只可選已定的轉折。未建立的位置會維持目前選取。'
        nxt=cg.children.addDropDownCommandInput('nextDir'+k,k.upper()+' 下一段方向',C.DropDownStyles.TextListDropDownStyle)
        for i,label in enumerate(('自動：跟下一段',*cuts.DIRECTIONS[1:])):nxt.listItems.add(label,i==0,'')
        nxt.isVisible=False
        menu.isVisible=False
        switch=cg.children.addBoolValueInput('cutFold'+k,k.upper()+' U 型折返（沿 −U 回程）',True,'',False)
        switch.isVisible=False
        switch.tooltip='L、S 指定往哪側繞，U 拖剝口高度。先保持孔距走彎，回程再收束。'
        depth=cg.children.addDistanceValueCommandInput('foldDepth'+k,k.upper()+' U 底深度',C.ValueInput.createByReal(2.4))
        depth.minimumValue=.1
        depth.maximumValue=9.5
        depth.isVisible=depth.isEnabled=False
        depth.tooltip='由出線面沿 +U 量至束軸最深處。拖動只改折返底部。'
        cuts.direction_field(cg.children,C,k).isVisible=False
        cuts.aim_fields(cg.children,C,k)
        cg.children.itemById('aimOn'+k).isVisible=False
        first=cg.children.addBoolValueInput('firstOn'+k,k.upper()+' 調第一彎',True,'',False)
        first.isVisible=False
        first.tooltip='直接拖第一彎的位置；取消勾選恢復原走線，剝口不動。'
        for axis,label in [('U','前後'),('S','左右'),('L','沿腳位')]:
            field=cg.children.addDistanceValueCommandInput('first'+axis+k,k.upper()+' 第一彎 '+label,
                                                           C.ValueInput.createByReal(0.))
            field.minimumValue=.1 if axis=='U' else -12.
            field.maximumValue=12.
            field.isVisible=False
            field.isEnabled=False
    h=inputs.addBoolValueInput('quickStatic','採用實測｜28 AWG 3 對（僅靜態配線）',True,'',False)
    h.tooltip='已知樣品：散線逐芯中心 R1.85；帶皮中心 R7.05。可生成測試 CAD，不可用於製造。'
    inputs.addBoolValueInput('layoutMode','緊彎試畫｜靜態示意，禁止製造',True,'',False)
    inputs.addBoolValueInput('kcFit','KC 靜態樣品｜僅 28 AWG 三對，料批未確認',True,'',False)
    inputs.itemById('kcFit').isVisible=False
    inputs.addBoolValueInput('fit5','三對樣品外皮貼模 R5｜中心 ≥7.05 mm，禁止製造',True,'',False)
    inputs.itemById('fit5').isVisible=False
    inputs.addStringValueInput('flatEnd','水平外包 2 mm（填 A 或 B，留空停用）','')
    inputs.itemById('flatEnd').isVisible=False
    inputs.itemById('smoothLocks').isVisible=False
    witness=inputs.addGroupCommandInput('witness','獨立靜態試片｜不接板座，僅另存 STEP')
    witness.isExpanded=False
    w=witness.children
    w.addDropDownCommandInput('witMode','樣品工位',C.DropDownStyles.TextListDropDownStyle)
    for i,title in enumerate(('3對｜水平外包 2，零直出','6對｜外皮貼模 R5','6對｜12 芯平排貼模 R2','6對｜12 芯平排貼模 R5','6對｜外皮 U，自填內 R','3對｜外皮貼模 R5')):
        w.itemById('witMode').listItems.add(title,i==0,'')
    for key,title in [('witD','圓截面外徑 mm'),('witPitch','平排中心節距 mm'),('witInside','U 內側 R mm')]:
        w.addStringValueInput(key,title,'')
        w.itemById(key).isVisible=False
    w.addTextBoxCommandInput('witNote','限定','三對試片，單層 Ø0.70、孔距 1.25。無接頭殼體，禁止製造。',5,True)
    w.addBoolValueInput('witSave','生成試片並另存 STEP｜禁止製造',False,'',False)
    inputs.addStringValueInput('layoutR','露芯中心線試畫下限 mm（1–6）','2.5')
    inputs.itemById("layoutR").isVisible=False
    inputs.addStringValueInput('layoutCap','骨架圓角上限 mm（選填，例 2）','')
    inputs.itemById("layoutCap").isVisible=False
    inputs.addBoolValueInput('layoutExport','另存試畫 STEP｜禁止製造',False,'',False)
    inputs.itemById("layoutExport").isVisible=False
    inputs.addBoolValueInput('freezePath','固定主路徑 → ② 兩端出線',False,'',False)
    inputs.addBoolValueInput('roundPath','舊版自動試剝長／全剝示意（會替換剝長）',False,'',False)
    z=inputs.addGroupCommandInput('staticPanel','V5 實測對照（僅預覽，不改生成）')
    z.isExpanded=False
    x=z.children
    x.addStringValueInput('v5File','本機 JSON 路徑','')
    x.addBoolValueInput('v5Read','載入 V5',False,'',False)
    x.addDropDownCommandInput('v5Rows','料號／條件 mm',C.DropDownStyles.TextListDropDownStyle)
    x.addBoolValueInput('v5Try','以實測尺寸比較',False,'',False)
    x.addTextBoxCommandInput('v5Note','','尚未載入實測。正式生成仍使用主選單規格。',5,True)
    inputs.addBoolValueInput('lockCurve','主路徑已鎖定（取消勾選才重畫）',True,'',False).isEnabled=False
    side=inputs.addDropDownCommandInput('flowSide','調整哪一端',C.DropDownStyles.TextListDropDownStyle)
    for k in 'AB':side.listItems.add(k+' 端',k=='A','')
    end_editor.form(inputs)
    for key,label in [('flowNext','確認兩端 → ③ 剝長與生成'),('flowResume','維持鎖定 → ② 兩端出線'),('flowRoute','返回① 查看主路徑')]:
        inputs.addBoolValueInput(key,label,False,'',False)
    for k in 'ab':
        quick=inputs.addDropDownCommandInput('preset'+k,k.upper()+' 快選 mm',C.DropDownStyles.TextListDropDownStyle)
        for i,label in enumerate(('使用下方數值','10（僅定位）','15','20')):quick.listItems.add(label,i==0,'')
        quick.isVisible=False
        inputs.addStringValueInput('strip'+k,''+k.upper()+' 外被剝除弧長 mm','15')
        inputs.itemById('strip'+k).isVisible=False
    inputs.addTextBoxCommandInput('reviewHelp17','','可比較原路與候選。青綠可採用；橙色可存成未驗證草稿。',2,True)
    for k,label in [('editAdopt28','採用建議並繼續編輯'),('editRoute28','微調 A／B 轉折與線身'),('editFinish28','微調 A／B 轉折與線身')]:
        inputs.addBoolValueInput(k,label,False,'',False).isVisible=False
    inputs.addBoolValueInput('reviewBack17','返回拉線',False,'',False)
    inputs.addBoolValueInput('reviewNext17','調整剝長 →',False,'',False)
    inputs.addTextBoxCommandInput('finishHelp17','','調整 A/B 剝長後先預覽。若外被彎太急，可在這頁預覽整段順線，不必返回。',2,True)
    inputs.addBoolValueInput('finishBack17','返回順線比較',False,'',False)
    inputs.addBoolValueInput('acceptCuts','採用對照剝長並重新檢查',False,'',False).isVisible=False
    inputs.addBoolValueInput('seamExtend20','順線可將外被路徑加長最多 3 mm',True,'',True)
    inputs.addBoolValueInput('seamDraft20','以候選當草稿（不能生成）',False,'',False).isVisible=False
    for k,label in [('seamNear39','貼原路徑順線（0.5 mm）'),('seamTry50','預覽整段順線'),('seamUse50','採用順線路徑'),('seamCancel50','取消順線預覽'),('seamUndo50','還原順線前路徑')]:
        inputs.addBoolValueInput(k,label,False,'',False).isVisible=False
    inputs.addBoolValueInput('flowRestore','取消本次剝長調整',False,'',False)
    inputs.addBoolValueInput('flowEnds','返回② 調整出線',False,'',False)
    group=inputs.addGroupCommandInput('stationGroup','轉折里程與中心線 R（詳情）')
    group.isExpanded=False
    group.isVisible=False
    group.children.addTextBoxCommandInput('stationText','','',8,True)
    slack=inputs.addGroupCommandInput('slackTest','進階診斷：解絞與單芯留料（不必設定）')
    slack.isExpanded=slack.isVisible=False
    x=slack.children
    x.addTextBoxCommandInput('slackHelp','','留白沿用原路。指定解絞軸長會重排該端對絞，先確認再加單芯彎。角度正負選側，0 關閉。長差限制只比同端露芯。',4,True)
    for k in 'ab':
        x.addStringValueInput('free'+k,k.upper()+' 解絞軸向 mm','')
        sel=x.addDropDownCommandInput('wireSel'+k,k.upper()+' 局部留料芯',C.DropDownStyles.TextListDropDownStyle)
        for i,n in enumerate(('不留料',*p.CORES)):sel.listItems.add(n,i==0,'')
        x.addStringValueInput('return'+k,k.upper()+' 回彎角 ±110°','')
    x.addStringValueInput('freeMax','最大解絞 mm（保守上界）','')
    x.addStringValueInput('lengthSpread','同端露芯最大長差 mm','')
    inputs.addBoolValueInput('bareStep','匯出零外皮示意 STEP（非成品）',False,'',False).isVisible=False
    inputs.addBoolValueInput('confirmTails','② 確認兩端，預覽中段',True,'',False).isEnabled=False
    inputs.addTextBoxCommandInput('wiringHelp','','按每芯順序填 A／B 實接孔號，兩張表同步。NC 是未用的孔；視圖朝向不改電氣接線。這裡先用幾何孔號，出圖前須核對原廠與實接。',3,True)
    advanced=inputs.addGroupCommandInput('endAdvanced','實接孔位')
    inputs.addTextBoxCommandInput('wiringA','A 端 Pin Define','待選接頭。',7,True)
    inputs.addTextBoxCommandInput('wiringB','B 端 Pin Define','待選接頭。',7,True)
    inputs.addTextBoxCommandInput('wiringStatus','','',3,True)
    advanced.children.addBoolValueInput('noJacket','原外皮全剝（示意）',True,'',False)
    advanced.children.addStringValueInput('shrinkZone','熱縮選填：自 A 起點,終點,內徑,外徑 mm','')
    advanced.children.itemById('shrinkZone').isVisible=False
    advanced.children.addStringValueInput('usableID','有效內徑 mm（選填）','')
    advanced.isExpanded=True
    f=advanced.children
    f.addTextBoxCommandInput('cutHelp','','暫用幾何孔 1–6，請核對實接孔位，並非電氣 Pin 1。導引點用 L,U,S（mm），以分號隔開。直出留白會自動調整。側轉先保留扁排，再在剝口前收束；預設 10 mm，可按空間微調。',3,True)
    for k in 'ab':
        tag=k.upper()
        f.addBoolValueInput('manual'+k,tag+' 手動設定第一彎與收束',True,'',False).isVisible=False
        on=f.addBoolValueInput('cutOn'+k,tag,True,'',True)
        on.isVisible=False
        f.addStringValueInput('map_'+k,tag+' 實接孔位','1,2,3,4,5,6')
        f.addBoolValueInput('reverse_'+k,tag+' 反轉接線孔號（不是旋轉接頭）',True,'',False)
        f.addStringValueInput('cutStraight'+k,tag+' 束軸直出 mm（留白自動）','')
        f.addStringValueInput('cutPinStraight'+k,tag+' 孔後不彎 mm','3')
        f.addStringValueInput('cutVia'+k,tag+' 導引點 L,U,S','')
        f.addStringValueInput('cutGather'+k,tag+' 彎後收束長 mm（側轉預設 10）','')
        for key in ('cutStraight','cutPinStraight','cutVia','cutGather'):f.itemById(key+k).isVisible=False
    f.itemById('cutHelp').isVisible=False
    f.addTextBoxCommandInput('cutReport','','',7,True)
    options.form(inputs,False,'模型試算最小半徑')
    group=inputs.itemById('routeOptions')
    group.isExpanded=False
    for name in ('shortest','obstacles','space'):
        group.children.itemById(name).isVisible=False
    group.children.itemById('viaHelp').text='依 A → B 加必經點：選圓邊中心或頂點，或填組立 XYZ（mm）。可選序號後拖箭頭。'
    inputs.itemById('custom').isExpanded=False
    inputs.itemById('confirmTails').isVisible=False
    for name in ('viaHelp','via','pointXYZ','pointIndex','viaPick',*options.ACTION_KEYS):
        group.children.itemById(name).isVisible=False
    cable_controls(inputs,True)
    return inputs

class Session:
    def __init__(self,doc,inputs):
        self.doc,self.inputs=doc,inputs
        self.local_specs={}
        self.local_joins={}
        self.pending_end=self.base_path=None
        self.calc=Calculator()
        self.turn=None
        self.proposal=None
        self.seam50=self.seamOffer50=self.seamUndo50=self.seam_edit28=None
        tails42.reset(self)
        self.refs={};self.draft=None;self.history27=[]
        self.dragging=False;self.drag_key=None
        self.handles={}
        self.first_seed={}
        self.nodes={};self.frame={};self.bad={};self.bad_point={}
        self.dirs={};self.history={};self.pool=[]
        self.path=None
        self.rays={}
        self.slack_ready=False
        self.bare=None
        self.preview_tails={}
        self.confirmed=None
        self.point=None
        self.group=None
        self.verified=None
        self.swap_note=None
        self.busy=False
        self.closed=False
        self.loaded_draft=None
        self.shelf_names=[]
        self.draft_dirty=False
        self.batch_entries=None
        try:self.shelf_action('draftRefresh',None,None)
        except Exception as e:self.draft_fields()('draftStatus').text='清單尚未載入。'+str(e)

        self.step=1
        self.step_side='A'
        self.painting=False
        self.peel_start=None
        self.sync_flow()

    def fixed_path(self):
        g=self.inputs.itemById
        return bool(self.path and g('lockCurve').value and getattr(self,'fixed_mode',False)
                    and not self.bare and not g('legacyArms').value)

    def can_submit(self):
        return not self.turn and self.seamOffer50 is None and bool(self.batch_entries or (self.verified is not None and not self.pending_end and
                    self.swap_note is None and (not self.fixed_path() or self.step==3)))

    def sync_flow(self):
        self.painting=True
        try:
            g=self.inputs.itemById
            def vis(names,on):
                for name in names.split():
                    field=g(name)
                    if getattr(field,'isVisible',None)!=bool(on):field.isVisible=bool(on)
            fixed=self.fixed_path()
            locked=bool(self.path and g('lockCurve').value)
            if not fixed:self.step=1
            route=self.step==1
            ends=self.step==2
            peel=self.step==3
            old=locked and not fixed
            normal=not locked
            ready=len(self.refs)==2
            legacy=g('legacyArms').value
            mode=g('flowTools').selectedItem.index
            trial=g('layoutMode').value
            special=mode==1
            vis('cableType',normal)
            vis('cableInfo',normal and (not legacy and not trial or special))
            vis('endStage',normal and not ready)
            vis('replaceBoards',route and bool(self.refs))
            # Hidden compatibility controls keep old draft/command data readable.
            vis('flowTools',False)
            f=self.draft_fields()
            f('draftBatch').isVisible=False
            for control in ('cableType','legacyArms','replaceBoards','flowTools','quickStatic','draftShelf','layoutMode','endAdvanced','routeOptions','custom'):
                if self.turn:g(control).isEnabled=False
                elif getattr(self,'turn_frozen',False):g(control).isEnabled=True
            self.turn_frozen=bool(self.turn)
            vis('quickStatic',False)
            vis('legacyArms',False)
            vis('smoothLocks',normal and ready and not legacy and special)
            vis('turnPanel',False)
            tf=g('turnPanel').children.itemById
            tf('turnYes').isVisible=tf('turnNo').isVisible=self.turn is not None
            vis('draftPanel',normal and not legacy and self.draft is not None and self.turn is None)
            vis('cutGuides',normal and legacy)
            vis('freezePath',normal and ready and not self.proposal and self.turn is None)
            vis('roundPath',normal and ready and (mode==3 or legacy) and not self.proposal and self.turn is None)
            vis('layoutMode',normal and not g('quickStatic').value and (mode==2 or trial))
            vis('kcFit',normal and trial and not g('quickStatic').value)
            sample=trial and g('kcFit').value
            vis('flatEnd fit5',normal and sample and not g('quickStatic').value)
            vis('layoutR',normal and trial and not sample)
            vis('layoutCap',normal and trial and not g('quickStatic').value)
            vis('layoutExport',peel and trial)
            vis('staticPanel witness',False)
            vis('routeOptions',normal and (special or legacy or mode==3))
            vis('endAdvanced',peel)
            for c in ('noJacket','usableID'):
                g('endAdvanced').children.itemById(c).isVisible=False
            adv=g('endAdvanced').children.itemById
            for k in ('map_a','map_b','reverse_a','reverse_b'):
                adv(k).isVisible=peel
            vis('custom',normal and (special or cable_key(self.inputs)=='custom'))
            vis('lockCurve',locked and route)
            vis('flowResume',fixed and route)
            vis('flowSide flowNext flowRoute',ends)
            for action in ('flowSide','flowNext','flowRoute'):
                g(action).isEnabled=not self.pending_end
            seam=peel and self.active42 and bool(self.path) and not self.local_specs and not self.bare and not trial
            vis('seamTry50',seam and self.seamOffer50 is None)
            vis('seamNear39',seam and self.seamOffer50 is None)
            vis('seamUse50',seam and self.seamOffer50 is not None and not self.seamOffer50['opt'].get('partial'))
            vis('editAdopt28',seam and self.seamOffer50 is not None and not self.seamOffer50['opt'].get('partial'))
            vis('editRoute28 editFinish28',bool(seam and self.seamOffer50 is None and not self.batch_entries))
            vis('seamCancel50',seam and self.seamOffer50 is not None)
            vis('seamDraft20',seam and self.seamOffer50 is not None and self.seamOffer50['opt'].get('partial'))
            vis('seamExtend20',seam and self.seamOffer50 is None)
            vis('seamUndo50',seam and self.seamOffer50 is None and self.seamUndo50 is not None)
            vis('flowRestore flowEnds',peel)
            vis('stripa stripb preseta presetb',peel or old)
            vis('acceptCuts',peel and getattr(self,'comparison',None))
            vis('stationGroup',fixed and not route and g('stationGroup').children.itemById('stationText').text)
            for k in 'AB':
                vis('local'+k,ends and k==self.step_side and g('flatEnd').value.strip().upper()!=k)
            f=self.draft_fields()
            f('draftQueue').isVisible=False
            if self.draft:
                panel=g('draftPanel').children.itemById
                panel('smoothTry').isVisible=not self.proposal and not self.active42
            drag=normal and ready and not legacy and bool(self.draft) and not self.proposal and self.turn is None
            vis('tails42',drag and not self.seam_edit28)
            edit_flow=bool(drag and self.active42)
            end_tune55.show(self,bool(edit_flow and self.seam_edit28))
            for i,k in enumerate('AB'):
                vis('done43'+k,edit_flow and not self.seam_edit28 and not self.done43[i])
                vis('edit43'+k,edit_flow and not self.seam_edit28 and self.done43[i])
            vis('quickSeam17',edit_flow and not self.smooth47 and not self.seam_edit28)
            vis('join42',edit_flow and all(self.done43) and not self.preview42)
            for i in (1,2,3):
                tab=self.inputs.tabs[i]
                enabled=bool(fixed and (i!=3 or peel))
                if tab.isEnabled!=enabled:tab.isEnabled=enabled
            self.wiring_preview()
            vis('reviewBack17 reviewNext17',seam)
            vis('finishBack17',seam)
            g('reviewNext17').isEnabled=self.seamOffer50 is None
            vis('use43',edit_flow and bool(self.preview42))
            vis('reopen43',bool(fixed and self.active42 and not self.local_specs))
            panel=g('draftPanel').children.itemById
            count=len(self.draft[1]) if self.draft else -1
            panel('insert43').isVisible=edit_flow and not self.seam_edit28
            panel('draftDelete').isVisible=not self.seam_edit28
            panel('editLocation29').isVisible=bool(edit_flow and self.seam_edit28)
            panel('insertOnRoute29').isVisible=bool(edit_flow and self.seam_edit28)
            panel('insertOnRoute29').isEnabled=bool(self.draft and len(self.draft[1])<4)
            panel('restoreVia48').isVisible=bool(edit_flow and not self.seam_edit28 and self.vias48 and not self.draft[1])
            for n in POINT_COUNTS:
                for prefix,on in [('segment43',edit_flow),('draftPick',bool(self.draft and not self.proposal and self.turn is None and not locked))]:
                    field=panel(prefix+str(n))
                    target=bool(on and n==count)
                    if field.isVisible!=target:field.isVisible=target
            panel('draftInsert').isVisible=not edit_flow
            if drag:
                tf=g('tails42').children.itemById
                handle_mode=tails42.mode60(self)
                tf('handleMode49').isVisible=edit_flow
                for i,k in enumerate('AB'):
                    for prefix,n,show in [('world49',3,handle_mode==0),('aim43',2,handle_mode==1),
                                          ('along60',1,handle_mode==2 and edit_flow and tails42.straight60(self,i))]:
                        for j in range(n):
                            q=tf(prefix+k+str(j))
                            visible=bool(edit_flow and not self.done43[i] and show)
                            if q.isVisible!=visible:q.isVisible=visible
                    tf('bendInfo45'+k).isVisible=edit_flow
                    if edit_flow:tf('bendInfo45'+k).text=tails42.angle_label(self,i)
                    status=self.report46.get(k) if edit_flow else None
                    tf('radiusInfo46'+k).isVisible=bool(status)
                    editable=bool(edit_flow and not self.done43[i])
                    candidate=self.smooth47 if editable and self.smooth47 and self.smooth47['i']==i else None
                    room=editable and len(self.bends45[i])<tails42.MAX_SEGMENTS-1
                    tf('lengthen46'+k).isVisible=bool(room and not candidate and status and status['active']
                                                     and status['radius']<status['limit'])
                    for dead in ('apply46','applyAdd48','cancel46','smoothSpan47'):
                        tf(dead+k).isVisible=False
                    if status:
                        radius=status['radius']
                        state='近似直線' if math.isinf(radius) else f'R {radius:.2f} mm'
                        if radius<status['limit']:
                            state+=f" 不足，需 R {status['limit']:g} mm"
                            if not status['active']:state+='；請先撤回到這一彎'
                        tf('radiusInfo46'+k).text=k+f" 第 {status['index']} 段｜"+state+'（拖曳估算）'
                    tf('addBend45'+k).isVisible=bool(room and not candidate)
                    tf('removeBend45'+k).isVisible=bool(editable and self.bends45[i] and not candidate)
                    tf('smoothTail47'+k).isVisible=bool(room and not candidate)
                    tf('useTail47'+k).isVisible=tf('cancelTail47'+k).isVisible=bool(candidate)
                    tf('smoothInfo47'+k).isVisible=bool(candidate)
                    if candidate:
                        label='自動補長' if candidate['extend'] else '不延長順線'
                        tf('smoothInfo47'+k).text=f"青線候選｜{label}，長度變化 {candidate['delta']:+.2f} mm，原尾點不動。"
                    saved=self.undo47[i]
                    tf('undoTail47'+k).isVisible=bool(editable and not candidate and saved and saved[0]==tails42.chain(self,i))
                if any(self.bends45):tf('old42').isEnabled=False
                else:tf('old42').isEnabled=True
                tf('spread42').isVisible=edit_flow
                tf('cancel42').isVisible=bool(self.preview42)
                tf('undo42').isVisible=bool(self.undo42) and self.active42
                if self.active42:
                    vis('turnPanel roundPath',False)
                    vis('freezePath',False)
                    panel('draftU').isVisible=False
                    vis('smoothLocks',bool(edit_flow and self.draft and self.draft[1]))
            prefix=('實測靜態｜逐芯 R1.85，外被中心 R7.05｜非製造\n' if g('quickStatic').value else '試畫禁製造｜') if trial else ''
            length=f"{self.path['length']:.2f} mm" if locked else ''
            if self.batch_entries:title=f'批次｜已選 {len(self.batch_entries)} 條待生成草稿'
            elif old:title='舊版路徑｜依預覽確認'+length
            elif route:
                title='① 主路徑｜'+('已鎖定 '+length if locked else '已選兩端，拖動控制點' if ready else '請選 '+('B' if 'A' in self.refs else 'A')+' 板座')
                if locked and self.local_specs:title+='。重畫前先在②恢復已改端。'
            elif ends:
                title='② '+self.step_side+' 端｜主路徑鎖定 '+length+'\n'
                if self.pending_end:title+='請先套用或取消此端預覽。'
                else:
                    title+=('已調整' if self.step_side in self.local_specs else '沿原路徑')+'。可直接進③。'
                    if getattr(self,'comparison',None) and g('summary').text==getattr(self,'flow_result',None):
                        a,b=self.comparison
                        g('summary').text=f'僅對照｜暫定剝長 A {a:.3f}、B {b:.3f} mm。可先調整端部，進③再確認，輸入未改。'
            else:
                title='③ 外被剝長｜'+(('僅可生成試畫' if trial else '預覽通過，可生成') if self.verified else '未通過；先看下方原因，再調整或預覽順線')+'\n'
                title+='已鎖定 '+length+'｜'+ '　'.join(k+(' 已調整' if k in self.local_specs else ' 沿原路') for k in 'AB')
            if self.active42 and not legacy:
                if ends:
                    vis('flowSide localA localB',False)
                    title='② 雙端形狀已固定｜'+length+'。先進③調剝長，再到④核對實接孔位。'
                if drag:
                    title='① 設定兩端｜'+ '　'.join(k+(' 已固定' if self.done43[i] else ' 待完成') for i,k in enumerate('AB'))+'\n'
                    if self.seam_edit28:
                        title='① 選 A／B 轉折或中段，接頭與出線軸固定。\n'
                    title+=('青綠預覽待採用' if self.preview42 else '調整後按「只預覽原路徑」。' if self.seam_edit28 else '兩端已固定，可直接按「畫好了 → 預覽順線」' if all(self.done43) else '組立 XYZ 拖位置，切「轉向」調角度，完成後固定該端。')
            if g('flowStatus').text!=prefix+title:g('flowStatus').text=prefix+title
        finally:self.painting=False

    def close(self):
        self.closed=True
        try:
            if self.group is not None and self.group.isValid:self.group.deleteMe()
        finally:self.calc.close()

    def first_point(self,k):
        f=cut_fields(self.inputs)
        if not f('manual'+k).value or k not in self.first_seed or not f('firstOn'+k).value:return None
        fields=[f('first'+axis+k) for axis in cuts.AXES]
        p.need(all(v.isValidExpression for v in fields),k.upper()+' 第一彎的位置無效。')
        point=[round(10*v.value,8) for v in fields]
        return point if point!=self.first_seed[k] else None

    def first_controls(self,k,port):
        f=cut_fields(self.inputs)
        toggle=f('firstOn'+k)
        manual=f('manual'+k).value
        for key in ('cutStraight','cutPinStraight','cutVia','cutGather'):f(key+k).isVisible=manual
        if not manual:port=None
        toggle.isVisible=port is not None
        active=port is not None and toggle.value
        fields=[f('first'+axis+k) for axis in cuts.AXES]
        for field in fields:
            field.isVisible=field.isEnabled=active
        if not active:
            self.first_seed.pop(k,None)
            self.handles.pop('first'+k,None)
            return
        if not f('manual'+k).value or k not in self.first_seed:
            cut=[round(f('cut'+axis+k).value*10,8) for axis in cuts.AXES]
            u=min(117.,max(9.,.75*cut[1]))
            q=[round(cut[0]*.75,8),round(u,8),round(cut[2]*.75,8)]
            for field,value in zip(fields,q):field.value=value/10
            self.first_seed[k]=q
        q=[10*v.value for v in fields]
        axes=(port['row'],port['exit'],p.cross(port['row'],port['exit']))
        cache=(*port['center'],*axes[0],*axes[1],*q)
        if self.handles.get('first'+k)==cache:return
        for i,(field,axis) in enumerate(zip(fields,axes)):
            origin=port['center']
            for j,(value,other) in enumerate(zip(q,axes)):
                if i!=j:origin=p.add(origin,other,value)
            p.need(field.setManipulator(C.Point3D.create(*(v/10 for v in origin)),C.Vector3D.create(*axis)),
                   '無法定位第一彎箭頭。')
        self.handles['first'+k]=cache

    def fold_handle(self,k,port):
        f=cut_fields(self.inputs)
        switch=f('cutFold'+k)
        switch.isVisible=port is not None
        w=f('foldDepth'+k)
        key='bottom'+k
        if port is None or not switch.value:
            self.handles.pop(key,None)
            w.isEnabled=w.isVisible=False
            return
        l,s=f('cutL'+k),f('cutS'+k)
        if not (l.isValidExpression and s.isValidExpression):
            w.isEnabled=False
            self.handles.pop(key,None)
            return
        base=cuts.world(port,[l.value*5,0.,s.value*5],True)
        signature=(*base,*port['exit'])
        if self.handles.get(key)!=signature:
            p.need(w.setManipulator(C.Point3D.create(*(v/10 for v in base)),C.Vector3D.create(*port['exit'])),
                   '無法定位 U 底深度箭頭。')
            self.handles[key]=signature
        w.isEnabled=w.isVisible=True

    def orientation(self,k,internal=False):
        f=cut_fields(self.inputs)
        angles=[]
        for name in ('aimTilt','aimSide'):
            w=f(name+k)
            if f('aimOn'+k).value:p.need(getattr(w,'isValidExpression',True),'偏角有誤。')
            x=w.value
            angles.append(round((float(x) if isinstance(x,str) else math.degrees(x))+180,8)%360-180)
        return (f(('nextDir' if internal else 'cutDir')+k).selectedItem.index,f('aimOn'+k).value,*angles)

    def set_orientation(self,k,state,internal=False):
        f=cut_fields(self.inputs)
        i,on,*angles=state[:4]
        item=f(('nextDir' if internal else 'cutDir')+k).listItems.item(i)
        if not item.isSelected:item.isSelected=True
        if f('aimOn'+k).value!=on:f('aimOn'+k).value=on
        for name,x in zip(('aimTilt','aimSide'),angles):
            w=f(name+k)
            if isinstance(w.value,str):w.value=str(x)
            elif abs(w.value-math.radians(x))>1e-9:w.value=math.radians(x)

    @staticmethod
    def spec(state):
        i,on,*angles=state[:4]
        d={}
        if i:d['direction']=cuts.DIR_KEYS[i]
        if on and any(angles):
            d['aim']=angles
            if len(state)>4 and not i:d['basis']=list(state[4])
        return d

    def sketch(self,k,key,port):
        f=cut_fields(self.inputs)
        switch=f('sketch'+k)
        switch.isVisible=False
        mode=bool(port and switch.value)
        fields=[f('cut'+axis+k) for axis in cuts.AXES]
        actions=('extend','undo','back','alignFold','axisFix')
        for id in (*actions,'node'):
            if id!='alignFold' or not mode:f(id+k).isVisible=mode
        if not mode:
            prev=self.nodes.pop(k,None)
            if prev:
                for w,x in zip(fields,prev[0][-1]):w.value=x/10
                self.set_orientation(k,self.dirs.pop(k)[-1])
                self.history.pop(k,None)
            return
        menu=f('node'+k)
        items=menu.listItems
        if k not in self.nodes or key=='end'+k.upper():
            if not all(v.isValidExpression for v in fields):return
            initial=[0.,max(1.,round(fields[1].value*10,8)),0.]
            self.nodes[k]=([initial],0)
            for w,x in zip(fields,initial):
                if abs(w.value-x/10)>1.e-10:w.value=x/10
            self.rays.pop(k,None)
            self.dirs[k]=[self.orientation(k)]
            self.history[k]=[]
        pts,index=self.nodes[k]
        dirs=self.dirs[k]
        hist=self.history[k]
        old=([v[:] for v in pts],index,dirs[:])
        target=index
        editing_valid=all(v.isValidExpression and math.isfinite(v.value) for v in fields)
        if key=='run'+k and k in self.rays and index==len(pts)-1:
            base,d=self.rays[k]
            w=f(key)
            p.need(w.isValidExpression,'沿段長度無效。')
            pts[index]=[round(x,8) for x in p.add(base,d,w.value*10)]
            for field,x in zip(fields,pts[index]):field.value=x/10
        if editing_valid and key in tuple('cut'+axis+k for axis in cuts.AXES):
            if index==0:
                pts[0]=[pts[0][0],round(fields[1].value*10,8),pts[0][2]]
                for j in (0,2):
                    if abs(fields[j].value-pts[0][j]/10)>1.e-10:fields[j].value=pts[0][j]/10
            else:pts[index]=[round(v.value*10,8) for v in fields]
        if key in tuple(id+k for id in ('cutDir','nextDir','aimOn','aimTilt','aimSide')):
            if key in ('aimTilt'+k,'aimSide'+k):f('aimOn'+k).value=True
            state=self.orientation(k,index<len(pts)-1)
            if index<len(pts)-1 and not state[0] and self.spec(state):
                basis=dirs[index][4] if len(dirs[index])>4 else tuple(p.sub(pts[index+1],pts[index]))
                if p.dot(basis,basis)>1e-10:state+= (basis,)
            dirs[index]=state
        if key=='node'+k:
            picked=menu.selectedItem.index if menu.selectedItem else 0
            if picked<len(pts):target=picked-1 if picked else len(pts)-1
        def snap():
            return len(pts)==3 and pts[0][1]>0 and pts[2][1]<pts[0][1]-2.5 and math.hypot(pts[1][0],pts[1][2])>=2.5
        restore=False
        # Momentary Fusion buttons report the click by input id. Do not
        # write back to the focused button or depend on a latched value.
        if key in tuple(id+k for id in actions):
            if key=='back'+k and hist:
                pts,target,dirs=hist.pop()
                restore=True
            elif key=='extend'+k and len(pts)<4 and target==len(pts)-1 and editing_valid:
                prev=pts[-2] if len(pts)>1 else [0.,0.,0.]
                if (pts[0][1]>=1 if len(pts)==1 else math.dist(prev,pts[-1])>=2.5):
                    if not dirs[-1][0] and self.spec(dirs[-1]):
                        base=prev
                        basis=tuple(p.sub(pts[-1],base))
                        if p.dot(basis,basis)>1e-10:dirs[-1]=dirs[-1][:4]+(basis,)
                    pts.append(pts[-1][:])
                    dirs.append((0,False,0.,0.))
                    target=len(pts)-1
            elif key=='undo'+k and len(pts)>1:
                pts.pop()
                dirs.pop()
                dirs[-1]=dirs[-1][:4]
                target=len(pts)-1
            elif key=='alignFold'+k and snap():
                a,b,c=pts
                pts[:]=[[0.,a[1],0.],[b[0],a[1],b[2]],[b[0],c[1],b[2]]]
                target=2
        lateral=math.hypot(pts[0][0],pts[0][2])
        auto=key=='roundPath' and 0<lateral<=.05+1.e-10
        if (key=='axisFix'+k or auto) and pts[0][1]>=1:
            pts[0]=[0.,pts[0][1],0.]
            if target==0:
                for j in (0,2):
                    if fields[j].value!=0:fields[j].value=0.
            if auto:self.axis_notes.append(f'{k.upper()} 第一段側偏 {lateral:.4f} mm，已沿原 U 對正。')
        f('axisFix'+k).isEnabled=math.hypot(pts[0][0],pts[0][2])>0 and pts[0][1]>=1
        if not restore and (pts!=old[0] or dirs!=old[2]):
            hist.append(old)
            del hist[:-64]
        self.nodes[k]=pts,target
        self.dirs[k]=dirs
        item=items.item(0 if target==len(pts)-1 else target+1)
        if not item.isSelected:item.isSelected=True
        if restore or target!=index or len(old[0])!=len(pts) or key in tuple(id+k for id in actions):
            for w,x in zip(fields,pts[target]):
                if not w.isValidExpression or abs(w.value-x/10)>1e-10:w.value=x/10
            self.set_orientation(k,dirs[target],target<len(pts)-1)
        menu.isEnabled=len(pts)>1
        prev=pts[-2] if len(pts)>1 else [0.,0.,0.]
        f('extend'+k).isEnabled=len(pts)<4 and target==len(pts)-1 and editing_valid and (pts[0][1]>=1 if len(pts)==1 else math.dist(prev,pts[-1])>=2.5)
        f('undo'+k).isEnabled=len(pts)>1
        f('back'+k).isEnabled=bool(hist)
        f('alignFold'+k).isVisible=False
        f('alignFold'+k).isEnabled=snap()
        self.frame[k]=([port['center']]+[cuts.world(port,v,True) for v in pts],target+1)
        return len(pts)-1,target

    def select_boards(self,key):
        g=self.inputs.itemById
        pick=g('endStage').children.itemById
        if key=='replaceBoards':
            if getattr(self,'ghost',None) and self.ghost.isValid:self.ghost.isVisible=False
            end_editor.clear(self)
            g('smoothLocks').value=g('flatEnd').value=''
            for field in self.wiring_fields().values():field.value=''
            g('wiringStatus').text=''
            g('kcFit').value=False
            g('fit5').value=False
            g('layoutMode').value=False
            g('quickStatic').value=False
            g('layoutR').value='2.5'
            g('layoutCap').value=''
            self.loaded_draft=None
            self.draft_dirty=False
            self.draft_fields()('draftName').value=''
            self.refs.clear()
            self.seam50=self.seamOffer50=self.seamUndo50=self.seam_edit28=None
            tails42.reset(self)
            self.recover42=None
            self.draft=None
            self.history27.clear()
            self.nodes.clear()
            self.rays.clear()
            self.handles.clear()
            self.path=self.bare=None
            for k in 'AB':
                field=pick('end'+k)
                field.isVisible=True
                field.clearSelection()
            g('endStage').isVisible=True
            pick('endA').hasFocus=True
        if key in ('endA','endB') and key[-1] not in self.refs:
            field=pick(key)
            if field.selectionCount:
                entity=field.selection(0).entity
                face,port=m.rim.locate(entity)
                p.need(all(math.dist(port['center'],other[1]['center'])>1 for other in self.refs.values()),'請選兩個不同板座。')
                self.refs[key[-1]]=(entity,port)
                field.isVisible=False
                if len(self.refs)==1:pick('endB' if key=='endA' else 'endA').hasFocus=True
        g('replaceBoards').isVisible=bool(self.refs)
        if len(self.refs)==2 and self.draft is None:
            self.draft=getattr(self,'recover42',None) or ([24.,24.],[],0)
            self.recover42=None
            self.draft_dirty=True
            self.draft_fields()('draftStatus').text='新草稿未存。輸入名稱後按「另存／更新草稿」。'
            self.history27.clear()
            self.drag_key=None
            self.handles.pop('draft',None)

    def draft_fields(self):
        return self.inputs.itemById('draftShelf').children.itemById

    def shelf_menu(self,book,name=None):
        f=self.draft_fields()
        items=f('draftList').listItems
        items.clear()
        self.shelf_names=list(book)
        for n,data in book.items():
            items.add(('⚠ 緊彎試畫｜' if data['settings'].get('layoutMode') else '已排入｜' if data.get('ready') else '草稿｜')+n,n==name,'')
        if book and name not in book:items.item(0).isSelected=True
        f('draftLoad').isEnabled=bool(book)

    def wiring_fields(self):
        return {}

    def wiring_record(self):
        return {}

    def wiring_snapshot(self,for_export=False):
        g=self.inputs.itemById
        f=cut_fields(self.inputs)
        p.need(len(self.refs)==2,'先選 A、B 兩端。')
        ends=[self.refs[k][1] for k in 'AB']
        cfg={'cable_type':cable_key(self.inputs)}
        if cfg['cable_type']!='28-6P':
            raw=g('custom').children.itemById('palette').value
            cfg['palette']=[c.strip().lstrip('#').upper() for c in raw.replace('，',',').split(',')]
        for (side,_),end in zip(wiring_data.PARTS,ends):
            cfg['map_'+side]=mapped_pins(f,side,end)
        return wiring_data.pins(ends,cfg)

    def wiring_preview(self):
        g=self.inputs.itemById
        if self.step!=3 or len(self.refs)!=2:return
        try:
            tables=self.wiring_snapshot()
            for k,rows in tables.items():g('wiring'+k).text=wiring_data.table_text(rows,k)
        except (ValueError,TypeError) as exc:
            for k in 'AB':g('wiring'+k).text=str(exc)

    def settings(self,restore=None):
        g=self.inputs.itemById
        groups=[(g,('stripa','stripb','smoothLocks','flatEnd','fit5','kcFit','layoutMode','layoutR','layoutCap','quickStatic')),
                (g('endAdvanced').children.itemById,
                 ('map_a','map_b','reverse_a','reverse_b','noJacket','shrinkZone','usableID')),
                (g('custom').children.itemById,('label','wire','od','palette','jacket')),
                (g('routeOptions').children.itemById,('flex','min_r'))]
        if restore is None:
            return dict(cableType=cable_key(self.inputs),wiring=self.wiring_record(),**{key:pick(key).value for pick,keys in groups for key in keys})
        for k,v in self.wiring_fields().items():v.value=restore.get('wiring',{}).get(k,'')
        g('cableType').listItems.item(tuple(p.CABLES).index(restore['cableType'])).isSelected=True
        if tuple(v.strip().upper() for v in restore.get('palette','').split(','))==p.LEGACY_DEFAULT_RGB:
            restore=dict(restore,palette=','.join(p.default_colors(restore['cableType'])[:6]))
        for pick,keys in groups:
            for key in keys:pick(key).value=restore.get(key,'') if key in ('flatEnd','smoothLocks') else restore.get(key,False) if key in ('kcFit','fit5','quickStatic') else restore.get(key,{'layoutMode':False,'layoutR':'2.5','layoutCap':''}.get(key)) if key.startswith('layout') else restore[key]

    def shelf_action(self,key,app,d):
        g=self.inputs.itemById
        f=self.draft_fields()
        if key=='draftCompare' and getattr(self,'ghost',None) and self.ghost.isValid and self.ghost.isVisible:
            self.ghost.isVisible=False
            f('draftStatus').text='已隱藏比較線。'
            app.activeViewport.refresh()
            return
        book=draft_book.read(self.doc)
        if key=='draftRefresh':
            self.shelf_menu(book,self.loaded_draft)
            f('draftStatus').text=('目前未存。' if self.draft_dirty else '')+f'已存 {len(book)} 條；待生成 {sum(bool(x.get("ready")) for x in book.values())} 條。'
            return
        if key=='draftCompare':
            sel=f('draftList').selectedItem
            p.need(sel and 0<=sel.index<len(self.shelf_names),'請先選一條已鎖線的草稿。')
            name=self.shelf_names[sel.index]
            data=book[name]
            locked=data.get('locked36')
            p.need(locked and self.group is not None and self.group.isValid and len(self.refs)==2,'請先選兩端，並選擇已鎖線儲存的方案。')
            faces=[m.resolve(d,t) for t in data['tokens']]
            p.need(faces==[self.refs[k][0] for k in 'AB'] and locked['ends']==[m.rim.locate(e)[1] for e in faces],'須同 A/B 且板座未移動。')
            pts=[]
            for _,ctrl in locked['parts']:
                for j in range(1 if pts else 0,25):
                    t=j/24;u=1-t
                    pts.extend((u**3*a+3*t*u*u*b+3*t*t*u*c+t**3*z)/10 for a,b,c,z in zip(*ctrl))
            coords=m.F.CustomGraphicsCoordinates.create(pts)
            if getattr(self,'ghost',None) and self.ghost.isValid:self.ghost.coordinates=coords
            else:self.ghost=self.group.addLines(coords,[],True,[])
            self.ghost.weight=2
            self.ghost.color=m.F.CustomGraphicsSolidColorEffect.create(C.Color.create(246,74,174,255))
            self.ghost.isVisible=True
            f('draftStatus').text='粉紅比較快照「'+name+'」僅示中心線，不新增實體或端口。再按一次隱藏。'
            app.activeViewport.refresh()
            return
        if key=='draftLoad':
            p.need(not self.draft_dirty and (not self.draft or f('draftName').value.strip()==(self.loaded_draft or '')),'未存，保留目前草稿。請先填名稱 → 另存／更新草稿 → 再選目標並載入。')
            item=f('draftList').selectedItem
            p.need(item is not None and item.index<len(self.shelf_names),'請先選一條草稿；若清單過期請按更新。')
            name=self.shelf_names[item.index]
            data=book[name]
            stored_bends=tails42.restore_bends(data)
            faces=[];ports=[]
            for i,t in enumerate(data['tokens']):
                try:
                    face=m.resolve(d,t);port=m.rim.locate(face)[1]
                    if data.get('locked36') and data['locked36']['ends'][i]!=port:raise ValueError('板座移動')
                except Exception:
                    if 'tails42' not in data:raise
                    face=port=None
                faces.append(face);ports.append(port)
            if None in ports:
                self.select_boards('replaceBoards')
                self.settings(data['settings'])
                self.active42=True
                g('tails42').children.itemById('old42').value=False
                self.offset42=deepcopy(data['tails42'])
                self.aim43=deepcopy(data.get('aim43',[[0.,0.],[0.,0.]]))
                self.bends45=stored_bends
                self.recover42=deepcopy(data['draft'])
                for k,face,port in zip('AB',faces,ports):
                    if port:
                        self.refs[k]=(face,port)
                        g('endStage').children.itemById('end'+k).isVisible=False
                missing='、'.join(k for k in 'AB' if k not in self.refs)
                self.loaded_draft=name
                f('draftName').value=name
                self.verified=None
                g('replaceBoards').isVisible=bool(self.refs)
                g('endStage').children.itemById('end'+missing[0]).hasFocus=True
                g('summary').text=f('draftStatus').text=missing+' 端失效或移動，請重選。保留局部尾端，必經點仍在組立座標，須重新預覽。'
                return
            if data.get('locked36'):
                p.need(data['locked36']['ends']==ports,'已存鎖定路徑的板座已變更，請先核對原組立。')
            self.select_boards('replaceBoards')
            self.refs=dict(zip('AB',zip(faces,ports)))
            self.draft=deepcopy(data['draft'])
            self.active42='tails42' in data
            g('tails42').children.itemById('old42').value=not self.active42
            if self.active42:
                self.offset42=deepcopy(data['tails42'])
                self.aim43=deepcopy(data.get('aim43',[[0.,0.],[0.,0.]]))
                self.bends45=stored_bends
                self.last42=smooth.points(self.draft,ports)
                saved=data.get('seam50')
                if isinstance(saved,dict) and 'source' in saved and 'parts' in saved:
                    self.seam50=saved
            g('legacyArms').value=g('lockCurve').value=False
            for k in 'AB':g('endStage').children.itemById('end'+k).isVisible=False
            g('replaceBoards').isVisible=True
            self.settings(data['settings'])
            cable_controls(self.inputs,False)
            self.loaded_draft=name
            f('draftName').value=name
            f('draftStatus').text='已載入。請確認走向後更新草稿或生成。'
            self.verified=None
            stored=data.get('locked36')
            if stored:
                self.local_specs=deepcopy(stored['specs'])
                for k in 'AB':end_editor.reset_fields(self,k)
                hint=stored.get('hint39')
                if isinstance(hint,list) and len(hint)==2 and isinstance(hint[1],list) and len(hint[1])==2 and all(type(x) in (int,float) and 14<=x<=100 for x in hint[1]):
                    self.last_window=(hint[0],tuple(hint[1]))
                self.path_update('freezePath',app,d,g('summary'))
                if not self.path or self.path['parts']!=stored['parts']:
                    self.verified=None
                    g('summary').text='草稿鎖定曲線重驗不符，停止生成，請重新載入原稿。'
                    return
            else:self.path_update('shelfLoaded',app,d,g('summary'))
            return
        name=f('draftName').value.strip()
        p.need(0<len(name)<=80,'請填草稿名稱（1–80 字）。')
        p.need(name not in book or self.loaded_draft==name,'已有同名草稿；請先載入或換新名稱。')
        p.need(self.draft is not None and len(self.refs)==2 and not g('legacyArms').value,
               '請在路徑草稿模式選好兩個板座。')
        faces=[m.rim.locate(self.refs[k][0])[0] for k in 'AB']
        trial=g('layoutMode').value
        p.need(name not in book or bool(book[name]['settings'].get('layoutMode'))==trial,'切換試畫／正式請另取草稿名稱。')
        p.need(not trial or key!='draftQueue','緊彎試畫不可排入正式批次。')
        record=dict(tokens=[m.face_ref(x) for x in faces],draft=deepcopy(self.draft),settings=self.settings(),ready=None)
        if self.active42:
            record['tails42']=deepcopy(self.offset42)
            record['aim43']=deepcopy(self.aim43)
            if any(self.bends45):record['bends45']=deepcopy(self.bends45)
            if self.seam_edit28:
                record['seam50']=dict(source=tails42.parts(self,validate=False),parts=tails42.edit_parts28(self),edit28=True)
            elif self.seam50:
                try:valid_seam=self.seam50['source']==tails42.parts(self,validate=not self.seam50.get('edit28'))
                except ValueError:valid_seam=False
                if valid_seam:record['seam50']=deepcopy(self.seam50)
        if self.path and g('lockCurve').value and self.fixed_mode and not self.bare:
            record['locked36']=dict(ends=self.path_ends,specs=self.local_specs,parts=self.path['parts'])
            if getattr(self,'last_window',None):
                rq,refs=self.path_entry(app)
                if self.last_window[0]==self.preview_key(rq,refs):
                    record['locked36']['hint39']=[self.preview_key(rq,refs,name),self.last_window[1]]
        if key=='draftQueue':
            e=self.finalize(app)
            record['ready']={k:e[k] for k in ('request','preview','guide_preview','wiring')}
        book[name]=record
        draft_book.write(self.doc,book)
        self.loaded_draft=name
        if record.get('locked36',{}).get('hint39'):
            self.last_window=record['locked36']['hint39']
            if getattr(self,'comparison',None):
                self.compare_stamp=(self.last_window[0],rq['cfg']['a'],rq['cfg']['b'])
        self.draft_dirty=False
        self.shelf_menu(book,name)
        f('draftStatus').text=f'已保存「{name}」。待生成 {sum(bool(x.get("ready")) for x in book.values())} 條。'

    def prepare_batch(self,d):
        entries=[]
        for name,data in draft_book.read(self.doc).items():
            ready=data.get('ready')
            if not ready:continue
            try:
                faces=[m.resolve(d,t) for t in data['tokens']]
                ends=[m.rim.locate(e)[1] for e in faces]
                request=ready['request']
                p.need(ends==request['ends'],'接頭位置或方向已變更，請重開草稿重新確認。')
                entry=m.record(faces,ends,deepcopy(request['cfg']))
                p.need(entry['request']==request,'設定已變更，請重開草稿、重新確認後排入。')
                entry.update(preview=ready['preview'],guide_preview=ready['guide_preview'],
                             draft_name=name,draft_ready=ready,wiring=ready.get('wiring'))
                entries.append(entry)
            except Exception as exc:
                raise ValueError(f'「{name}」不能批次生成：{exc}') from exc
        p.need(entries,'沒有已排入的草稿。先確認完整預覽，再按「加入待生成」。')
        return entries

    def edit_draft(self,key,ends,rows):
        f=self.inputs.itemById('draftPanel').children.itemById
        if self.draft is None:
            rows.append('請選 A、B 板座。已選的板座會鎖定，需重選時按「換接頭」。')
            return [],[]
        lengths,extra,sel=self.draft
        old=(lengths[:],[q[:] for q in extra],sel)
        n=len(extra)
        menu=f(f'draftPick{n}')
        axes=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]
        def points():
            a,b=[p.add(e['center'],e['exit'],u) for e,u in zip(ends,lengths)]
            if self.seam_edit28:
                base,mid,_,_=self.seam_edit28
                return [base[mid[0]][1][0],*extra,base[mid[-1]][1][3]]
            if self.active42:
                # Middle waypoints connect the actual last tip on each side.
                a,b=(tails42.tail(self,i)[-1] for i in range(2))
            return [a,*extra,b]
        if self.active42 and key==f'segment43{n}':
            seg=f(key).selectedItem
            if seg:self.segment43=seg.index
        if key==f'draftPick{n}' and menu.selectedItem:
            index=menu.selectedItem.index
            if index<len(extra)+2:sel=index
            else:rows.append('此點尚未建立。先選前一點，再按「在後段加點」。')
        if key=='draftUndo' and self.history27:
            saved,extra,sel=self.history27.pop()
            if not self.active42:lengths=saved
        elif key=='insertOnRoute29' and self.seam_edit28:
            p.need(not any(c.isdigit() for c in self.inputs.itemById('smoothLocks').value),
                   '目前有編號鎖點；請先清除中間點編號鎖定，或直接拖既有的非鎖定點。')
            self.seam_edit28=tails42.insert_on_route29(self,self.segment43,(.25,.5,.75)[f('editLocation29').selectedItem.index])
            end_tune55.begin(self)
            extra=deepcopy(self.seam_edit28[2])
            sel=self.segment43+2
            self.history27.clear()
            old=(lengths[:],[q[:] for q in extra],sel)
            self.draft_dirty=True
        elif self.active42 and key=='insert43' and not self.seam_edit28:
            sel=tails42.insert_on(self,extra,points(),self.segment43)
            self.reroute48=False
        elif key=='draftInsert' and sel!=1 and len(extra)<4:
            i=max(0,sel-1)
            pts=points()
            extra.insert(i,[(x+y)*.5 for x,y in zip(pts[i],pts[i+1])])
            sel=i+2
        elif key=='draftDelete' and not self.seam_edit28 and 2<=sel<len(extra)+2:
            extra.pop(sel-2)
            # Stay on a neighboring waypoint, or return to A when none remain.
            sel=min(sel,len(extra)+1) if extra else 0
        elif key=='draftU' and sel<2:
            w=f(key)
            p.need(w.isValidExpression and math.isfinite(w.value),'直出長度無效。')
            lengths[sel]=round(w.value*10,8)
        elif waypoint_axis(key) and 2<=sel<len(extra)+2:
            slot,i=waypoint_axis(key)
            if slot==sel and (not self.seam_edit28 or slot-1 not in self.seam_edit28[3]):
                w=f(key)
                p.need(w.isVisible and w.isEnabled and w.isValidExpression and math.isfinite(w.value),'控制點位移無效。')
                extra[slot-2][i]=ends[0]['center'][i]+w.value*10
        if key!='draftUndo' and old[:2]!=(lengths,extra):
            if not self.dragging or self.drag_key!=key:self.history27.append(old)
            self.drag_key=key if self.dragging else None
            del self.history27[:-64]
        self.draft=(lengths,extra,sel)
        pts=points()
        count=len(extra)
        if self.active42:
            self.segment43=min(max(self.segment43,0),count)
            item=f(f'segment43{count}').listItems.item(self.segment43)
            if not item.isSelected:item.isSelected=True
            f('insert43').isEnabled=count<4
        selected=0 if sel==0 else len(pts)-1 if sel==1 else sel-1
        self.frame['draft']=([ends[0]['center'],*pts,ends[1]['center']],selected+1)
        item=f(f'draftPick{count}').listItems.item(sel)
        if not item.isSelected:item.isSelected=True
        f('draftUndo').isEnabled=bool(self.history27)
        f('draftInsert').isEnabled=sel!=1 and count<4
        f('draftDelete').isEnabled=sel>=2
        cache=self.handles.setdefault('draft',{})
        marker=(sel,count)
        rebind=cache.get('active')!=marker or key in ('draftDelete','draftUndo','draftInsert','insert43')
        active=['draftU'] if sel<2 and not self.active42 else ([f'draftPoint{sel-1}{axis}' for axis in 'XYZ'] if sel>=2 else [])
        if self.seam_edit28 and (sel-1 in self.seam_edit28[3] or getattr(self,'end55sel',None)):active=[]
        all_ids=['draftU',*(f'draftPoint{n}{axis}' for n in range(1,5) for axis in 'XYZ')]
        # Retire old screen handles before rebinding any new selection.
        for ident in all_ids:
            if rebind or ident not in active:
                w=f(ident)
                if w.isVisible:w.isVisible=False
                if w.isEnabled:w.isEnabled=False
        for ident in active:
            w=f(ident)
            if ident=='draftU':
                origin=ends[sel]['center']
                axis=ends[sel]['exit']
                value=lengths[sel]
            else:
                _,i=waypoint_axis(ident)
                origin=pts[selected][:]
                axis=axes[i]
                origin[i]=ends[0]['center'][i]
                value=pts[selected][i]-origin[i]
            sig=(*origin,*axis)
            if key!=ident and (not w.isValidExpression or abs(w.value*10-value)>1.e-7):
                w.value=value/10
            if rebind or cache.get(ident)!=sig:
                p.need(w.setManipulator(C.Point3D.create(*(v/10 for v in origin)),C.Vector3D.create(*axis)),'無法定位控制點箭頭。')
                cache[ident]=sig
            if not w.isEnabled:w.isEnabled=True
            if not w.isVisible:w.isVisible=True
        cache['active']=marker
        rows.append('暫用幾何孔位，非電氣驗證。橘 A → '+(' → '.join(str(i+1) for i in range(len(extra)))+' → ' if extra else '')+'藍 B。綠框為選取點。')
        for i,u in enumerate(lengths):
            if u<1:
                self.bad['draft']=1 if i==0 else len(pts)
                raise ValueError('AB'[i]+' 端直出需至少 1 mm。')
        for i,(a,b) in enumerate(zip(pts,pts[1:]),1):
            if math.dist(a,b)<1.-1.e-8:
                self.bad['draft']=i+1
                raise ValueError(f'轉折 {i} 至 {i+1} 間不足 1 mm，請移動其中一點。')
        return [[ [e['center'],e['exit']],[q,None] ] for e,q in zip(ends,(pts[0],pts[-1]))],extra

    def flat_choice(self):
        g=self.inputs.itemById
        if not (g('layoutMode').value and g('kcFit').value):return None
        side=g('flatEnd').value.strip().upper()
        p.need(side in ('','A','B'),'水平試畫請填 A 或 B，留空為一般。')
        return side or None

    def smooth_action(self,key,app,d,summary):
        g=self.inputs.itemById
        p.need(self.draft and not g('lockCurve').value and not g('legacyArms').value and not self.batch_entries,'請先選兩端，使用未固定、非批次的路徑草稿。')
        p.need(not g('endAdvanced').children.itemById('noJacket').value,'順線限有外皮骨架。')
        if key=='smoothCancel':
            self.proposal=None
            self.show_proposal(False)
            self.draw(app,d,{},None,{})
            summary.text='已取消，原草稿與歷史不變。'
            return
        faces,ends=zip(*(m.rim.locate(self.refs[k][0]) for k in 'AB'))
        ends=list(ends)
        p.need(ends==[self.refs[k][1] for k in 'AB'],'板座已變動，請重新確認。')
        stamp=deepcopy((self.draft,self.settings(),ends))
        if key=='smoothApply':
            p.need(self.proposal and self.proposal[0]==stamp,'草稿或條件有變，請重新預覽。')
            _,candidate,path,msg=self.proposal
            self.proposal=None
            self.show_proposal(False)
            moved=self.draft[:2]!=candidate[:2]
            if moved:
                self.history27.append(deepcopy(self.draft))
                del self.history27[:-64]
                self.draft=deepcopy(candidate)
                self.draft_dirty=True
                self.draft_fields()('draftStatus').text='順線未存。更新將解除本條原排隊，請重新預覽後再排入。'
            self.verified=None
            self.path_update('smoothDone',app,d,summary)
            self.draw(app,d,{},dict(path=path['path'],via=[]),{})
            summary.text=('靜態試畫，禁止製造。' if g('layoutMode').value else '')+('已套用，草稿回上一步可復原。' if moved else '就地圓滑，未新增撤回步驟。')+'請按固定主路徑，進入②。'+msg
            return
        self.proposal=None
        self.show_proposal(False)
        self.draw(app,d,{},None,{})
        trial=g('layoutMode').value
        sample=trial and g('kcFit').value
        flat=self.flat_choice()
        locks=g('smoothLocks').value+' '+(flat or '')
        cap=float(g('layoutCap').value) if trial and g('layoutCap').value.strip() else None
        p.need(not flat or cap,'水平 2 mm 請另填其餘彎的骨架圓角。')
        p.need(cap is None or 1<=cap<=50,'試畫圓角限 1–50 mm。')
        flex=float(options.fields(self.inputs).itemById('flex').value)
        jr=float(options.fields(self.inputs).itemById('min_r').value)
        def compile_one(t):
            arms=[[[e['center'],e['exit']],[q,None]] for e,q in zip(ends,(t[1],t[-2]))]
            data=self.calc.solve(dict(side='skeleton',kc_sample=sample,layout_cap=cap,flat_end=flat,arms=arms,draft_points=t[2:-2],flex=flex,jacket_r=jr,static_fit=g('quickStatic').value))
            p.need(not data.get('compact') and not data.get('continuous_u'),data.get('reason') or '原轉角需合併或縮小，請拉開相鄰轉折。')
            return data
        preview_pair=None
        def verify(path):
            nonlocal preview_pair
            rq,refs=self.path_entry(app,candidate=(path,ends))
            preview_pair=None
            try:
                v=self.calc.solve(dict(side='window',job=rq))
            except diag.Fault:raise
            except ValueError as e:
                preview_pair,reason=self.compare_window(rq,refs,path)
                if not preview_pair:raise ValueError(str(e)+' 對照未通過。'+reason) from e
                return
            p.need(abs(v['total']-path['length'])<1e-6,'候選長度不一致。')
        cand,path,msg=smooth.suggest(self.draft,ends,locks,compile_one,verify)
        self.draw(app,d,{},dict(path=path['path'],via=[]),{})
        if preview_pair:msg='暫定剝長 A/B %g/%g mm，僅檢視，原值保留。'%preview_pair+msg
        self.proposal=(stamp,cand,path,msg)
        self.show_proposal(True)
        summary.text=('靜態試畫，禁止製造。' if trial else '')+('水平 2 mm，未驗殼體。' if flat else '')+'紫色原稿／青色候選。未套用，無自動避障。\n'+msg

    def show_proposal(self,on):
        f=self.inputs.itemById('draftPanel').children.itemById
        for k in ('smoothCancel','smoothApply'):f(k).isVisible=on

    def seam_action50(self,key):
        app=C.Application.get()
        d=m.ready(app,self.doc)
        summary=self.inputs.itemById('summary')
        p.need(self.fixed_path() and self.step==3 and self.active42 and not self.local_specs and not self.bare and not self.batch_entries,
               '先固定雙端走線、進入③；局部手動出線與批次請先退出。')
        if key=='seamCancel50':
            self.seamOffer50=None
            self.path_update('seamRefresh',app,d,summary)
            return
        job,refs=self.path_entry(app)
        if key in ('seamTry50','seamNear39'):
            cfg=job['cfg']
            raw=self.inputs.itemById('smoothLocks').value
            tokens=raw.upper().replace('，',' ').replace(',',' ').split()
            p.need(all(t in ('A','B') or t.isascii() and t.isdigit() for t in tokens),'鎖點請輸入 A、B 或中間點編號，例如 1,3。')
            ids=[int(t) for t in tokens if t.isdigit()]
            p.need(all(1<=i<=len(self.draft[1]) for i in ids),'數字鎖點必須是存在的中間點。')
            locked=[self.draft[1][i-1] for i in ids]
            answer=self.calc.solve(dict(side='seam50',job=job,locked=locked,iteration_trial=key=='seamNear39',
                                        extend=bool(self.inputs.itemById('seamExtend20').value)))
            first=''
            for opt in answer['options']:
                if opt.get('partial'):
                    issue=self.calc.solve(dict(side='seamGuard56',job=job,after=opt['parts']))['issue']
                    if issue:
                        if not first:first=issue
                        continue
                    self.seamOffer50=dict(job=job,refs=refs,opt=opt,before=answer['before'])
                    break
                if not opt['jacket_ok']:continue
                try:
                    self.calc.solve(dict(side='window',job=dict(job,cfg=dict(cfg,path_lock=opt['parts']))))
                except diag.Fault:raise
                except ValueError as exc:
                    if not first:first=str(exc)
                    continue
                self.seamOffer50=dict(job=job,refs=refs,opt=opt,before=answer['before'])
                break
            p.need(self.seamOffer50,'原路徑未變更。沒有候選同時通過外被與單芯預覽。'+first)
            before,after=answer['before'],opt['after']
            try:self.draw(app,d,{},dict(path=self.path['path'],via=[]),{})
            except Exception:
                self.seamOffer50=None
                raise
            if opt.get('drift'):
                drift=opt['drift']
                summary.text=(f"紫＝原路徑／青＝候選／黃＝最大偏移位置。\n"
                              f"顯示點相差 {drift['sample_mm']:.3f} mm；全線上界 {drift['bound_mm']:.3f} mm（限 0.500 mm）。\n"
                              f"外被最低 R {after['radius']:.3f} mm；未套用、未驗整機干涉。")
                return
            if opt.get('partial'):
                summary.text=(f"橙色候選｜接縫已重新對向，長度變化 {opt['delta']:+.2f} mm。"
                              "可採為草稿，不可生成。\n還卡在："+opt['issue'])
                return
            if opt.get('tail_offset'):
                summary.text=(f"青綠候選｜B 尾段自動攤彎，路徑最大偏移 {opt['shift']:.2f} mm，"
                              f"長度變化 {opt['delta']:+.2f} mm。"
                              "外被、逐芯與接頭端面已驗；未驗整機避障，尚未套用。")
                return
            if opt.get('whole'):
                summary.text=(f"青綠候選｜整段重算，長度變化 {opt['delta']:+.2f} mm。"
                              f"外被最低 R {after['radius']:.2f} mm，逐芯與模型淨距已重驗。"
                              "接頭、出線方向、鎖點與剝長不變；尚未套用。"
                              + (" 手拉點可微移，未檢查組立避障。" if opt.get('soft_route') else ""))
                return
            if opt.get('core_fix'):
                summary.text=(f"青綠候選｜{before['key']}（{before['label']}）原單芯未通過；"
                              f"候選單芯已通過，外被最低 R {after['radius']:.2f} mm。"
                              "接頭、路徑點與剝長不動，尚未套用。")
                return
            summary.text=(f"青綠候選｜外被最低 R {before['radius']:.2f} → {after['radius']:.2f} mm，"
                          f"曲線最大位移 {opt['shift']:.2f} mm。接頭、路徑點與剝長不動。"
                          '單芯預覽通過，未套用；未檢查組立避障。')
            return
        undo=key=='seamUndo50'
        draft_only=key=='seamDraft20'
        prev=(self.seam50,self.path)
        if undo:
            p.need(self.seamUndo50 and self.seam50 and self.seam50['source']==tails42.parts(self),'沒有可還原的順線，或路徑點已改。')
            data,path=self.seamUndo50
        else:
            offer=self.seamOffer50
            p.need(offer and (job,refs)==(offer['job'],offer['refs']),'端點、路徑或剝長已改，請重新預覽。')
            opt=offer['opt']
            if opt.get('drift'):
                v=self.calc.solve(dict(side='routeDrift39',before=job['cfg']['path_lock'],after=opt['parts']))
                p.need(v.get('drift'),'無法確認 0.5 mm 內，未套用。請重新順線。')
            p.need(draft_only==bool(opt.get('partial')),
                   '未通過候選只能採為草稿，不能正式採用。')
            if draft_only:
                issue=self.calc.solve(dict(side='seamGuard56',job=job,after=opt['parts']))['issue']
                p.need(not issue,issue or '')
            editing=bool(self.seam_edit28 or (self.seam50 and self.seam50.get('edit28')))
            data=dict(source=tails42.parts(self,validate=not editing),parts=opt['parts'],edit28=editing)
            flex,jacket,profile=tails42.limits(self)
            path=self.calc.solve(dict(side='tails42',parts=data['parts'],static=False,flex=flex,jacket=jacket,route_material=profile,draft=draft_only))
        fields=self.draft_fields()
        status=fields('draftStatus')
        before={key:getattr(self,key,None) for key in (
            'seam50','path','base_path','last42','seamUndo50','draft_dirty','step','fixed_mode','bare','verified','seam_edit28')}
        self.seamOffer50=None
        try:
            self.seam50,self.path=data,path
            self.seam_edit28=None
            self.base_path,self.last42=path,path['path']
            self.seamUndo50=None if undo else prev
            self.draft_dirty=True
            self.path_update('seamRefresh',app,d,summary)
            p.need(self.fixed_path() and self.step==3,'路徑鎖定在重新整理時遺失。')
            p.need(undo or draft_only or self.verified,'重新檢查未通過。'+summary.text)
            if draft_only:self.verified=None
        except Exception:
            for key,value in before.items():setattr(self,key,value)
            self.inputs.itemById('lockCurve').value=True
            self.path_update('seamRefresh',app,d,summary)
            raise
        status.text='目前曲線尚未存草稿。'
        summary.text=('已還原原路徑。' if undo else '已採為未驗證草稿，不能生成。' if draft_only else '已採用順線路徑。接頭、鎖點與剝長未變。')+'\n'+summary.text

    def path_entry(self,app,make_entry=False,candidate=None):
        path,expected=candidate if candidate else (self.path,self.path_ends)
        f=cut_fields(self.inputs)
        cfg=dict(a=0.,b=0.,total=0,bow=0,path_lock=path['parts'])
        if self.active42 and not self.local_specs:cfg['draft_route_r']=True
        options.read(self.inputs,cfg,None)
        p.need(not any(cfg.get(x) for x in ('via','boxes','shortest','avoid')),'骨架模式不使用額外必經點、自動尋路或避障。')
        cfg['cable_type']=cable_key(self.inputs)
        if cfg['cable_type']=='28-6P':cfg.pop('palette',None)
        if self.inputs.itemById('quickStatic').value:
            p.need(cfg['cable_type']=='28-3P' and self.inputs.itemById('layoutMode').value and
                   self.inputs.itemById('kcFit').value and self.inputs.itemById('fit5').value and
                   not self.flat_choice() and not path.get('trial_cap') and cfg.get('flex',6)==6 and
                   cfg.get('min_r',10)==10,'實測靜態只適用 28 AWG 三對、原始 R 欄位和一般固定路徑。')
        adv=self.inputs.itemById('endAdvanced').children.itemById
        if self.inputs.itemById('layoutMode').value:
            p.need(not adv('noJacket').value and (candidate or self.fixed_mode) and not self.inputs.itemById('legacyArms').value,'試畫限雙端固定骨架、有外皮、無熱縮。')
            if self.inputs.itemById('kcFit').value:
                p.need(cfg['cable_type']=='28-3P','樣品只供 28 AWG 三對示意，請確認線材。')
                cfg['kc_sample']='KC-28-3P-static-v1'
                if self.flat_choice():cfg['flat_end']=self.flat_choice()
                cfg['layout_r']=1.5+.70/2
                if self.inputs.itemById('fit5').value:cfg['fit5']=True
            else:cfg['layout_r']=float(self.inputs.itemById('layoutR').value)
            p.need(1<=cfg['layout_r']<=6,'試畫單芯 R 請輸入 1–6 mm。')
        else:
            p.need(not path.get('trial_cap'),'試畫圓角，請解鎖並按正式規則重新固定。')
            if path.get('route_material')==cfg['cable_type'] and cfg['cable_type'] in p.ROUTE_R_PROFILES:
                cfg['route_r']='static-fit-v1'
        zone=adv('shrinkZone').value.strip()
        if adv('noJacket').value and zone:
            try:values=[float(x) for x in zone.replace('，',',').split(',')]
            except ValueError:values=[]
            p.need(len(values)==4 and all(math.isfinite(x) for x in values),'熱縮請輸入起點,終點,內徑,外徑（mm）。')
            cfg['sleeve']=values
        raw='' if adv('noJacket').value else adv('usableID').value.strip()
        if raw:cfg['usable_id']=float(raw)
        p.check_cable(cfg['cable_type'])
        faces=[];ends=[]
        for k in 'ab':
            face,port=m.rim.locate(self.refs[k.upper()][0])
            faces.append(face);ends.append(port)
            cfg['map_'+k]=mapped_pins(f,k,port)
            cfg[k]=float(self.inputs.itemById('strip'+k).value)
        if self.inputs.itemById('lockCurve').value and self.slack_ready:
            w=self.inputs.itemById('slackTest').children.itemById
            for k in 'ab':
                raw=w('free'+k).value.strip()
                if raw:cfg.setdefault('fan_free',{})[k.upper()]=float(raw)
                index=w('wireSel'+k).selectedItem.index
                angle=float(w('return'+k).value.strip() or '0')
                if index and angle:
                    p.need(raw,k.upper()+' 端請明確指定解絞軸向範圍。')
                    cfg.setdefault('fan_return',{})[k.upper()+'.'+p.CORES[index-1]]=angle
            for key,name in [('freeMax','free_max'),('lengthSpread','length_spread')]:
                raw=w(key).value.strip()
                if raw:cfg[name]=float(raw)
        p.need(ends==expected and math.dist(ends[0]['center'],ends[1]['center'])>1.,'板座已變更，請重新預覽。')
        if make_entry:
            return m.record(faces,ends,cfg)
        return dict(ends=ends,cfg=cfg),[m.face_ref(x) for x in faces]

    def static_action(self,key):
        from . import measured
        get=self.inputs.itemById('staticPanel').children.itemById
        menu=get('v5Rows')
        note=get('v5Note')
        try:
            if key in ('v5File','v5Read'):
                self.static_rows=[]
                menu.listItems.clear()
                note.text='請按載入 V5。'
                if key=='v5File':return
                self.static_rows=measured.read(get('v5File').value)
                for i,(title,_) in enumerate(self.static_rows):menu.listItems.add(f'{i+1}｜'+title,i==0,'')
            item=menu.selectedItem
            if not item:note.text='請載入並選擇一組。';return
            title,row=self.static_rows[item.index]
            spec=p.CABLES[cable_key(self.inputs)]
            job=None
            if key=='v5Try' and self.path and self.inputs.itemById('lockCurve').value and not self.bare:
                job,_=self.path_entry(C.Application.get())
            note.text=measured.compare(row,spec,job,self.calc.solve)+'｜來源條件 '+title
        except Exception as exc:
            note.text='未套用｜'+(str(exc) if isinstance(exc,ValueError) else '請檢查本機 JSON 位置及 V5 格式。')

    def preview_key(self,rq,refs,name=None):
        import json,hashlib
        cfg={k:v for k,v in rq['cfg'].items() if k not in ('a','b')}
        data=[name if name is not None else self.loaded_draft,refs,rq['ends'],cfg,self.local_specs]
        return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()

    def compare_window(self,rq,refs,target=None):
        # No draft, input, worker request or generation state is committed here.
        cfg=rq['cfg']
        route=target if target is not None else self.path
        sig=self.preview_key(rq,refs)
        last=getattr(self,'last_window',None)
        choices=[]
        if last and last[0]==sig:choices.append(last[1])
        cuts=(cfg['a'],cfg['b'])
        if not all(math.isfinite(v) for v in cuts):return None,'請輸入有限數值。'
        choices.extend(tuple(x if 14<=x<=100 else n for x in cuts) for n in (15.,20.))
        choices.extend([(15.,15.),(20.,20.)])
        choices.extend(route.get('pairs',[])[:4])
        choices.extend([(25.,25.),(35.,35.)])
        tried={cuts}
        first=''
        for a,b in choices:
            if (a,b) in tried or not (14<=a<=100 and 14<=b<=100 and a+b<route['length']):continue
            tried.add((a,b))
            try:
                job=dict(rq,cfg=dict(cfg,a=a,b=b))
                v=self.calc.solve(dict(side='window',job=job))
                p.need(abs(v['total']-route['length'])<1e-6,'中心線長度變更。')
                p.need(len(v['guide_details'])==2 and all(len(t['cores'])==len(p.core_keys(rq['cfg'])) for t in v['guide_details']),'逐芯資料不完整。')
                report=self.calc.solve(dict(side='stations',parts=cfg['path_lock'],cuts=[a,b],limit=p.jacket_limit(cfg)))
            except diag.Fault:raise
            except ValueError as e:
                if not first:first=f'A/B {a:g}/{b:g} mm｜{e}'
                if len(tried)>=(4 if target is not None else 8):break
                continue
            if target is not None:return (a,b),""
            self.last_window=(sig,(a,b))
            self.comparison=(a,b)
            return (v,report),''
        return None,first or '可試的剝長超過中心線可用空間。'

    def path_update(self,key,app,d,summary):
        if self.active42 and self.path:self.hit42=None
        self.stationPeak50=None
        self.comparison=None
        self.inputs.itemById('acceptCuts').isVisible=False
        compare=False
        notice=''
        fixed=key=='freezePath'
        if fixed:key='roundPath'
        f=cut_fields(self.inputs)
        g=self.inputs.itemById
        trial=g('layoutMode').value
        sample=trial and g('kcFit').value
        lock=g('lockCurve')
        draft_mode=not g('legacyArms').value
        adv=g('endAdvanced').children.itemById
        manual_bare=adv('noJacket').value
        adv('shrinkZone').isVisible=manual_bare
        adv('usableID').isVisible=not manual_bare
        slack=g('slackTest').children.itemById
        if key=='roundPath':
            self.slack_ready=False
            for k in 'ab':
                slack('free'+k).value=slack('return'+k).value=''
                slack('wireSel'+k).listItems.item(0).isSelected=True
        if not (key in ('fit5','layoutMode','layoutR','min_r','flex','usableID','cableType','wire','od','map_a','map_b','reverse_a','reverse_b','palette','jacket','label') and lock.value and self.path and not self.bare) and key not in ('lockCurve','stripa','stripb','redraw','seamRefresh','bareStep','freea','freeb','returna','returnb','wireSela','wireSelb','lengthSpread','freeMax'):
            self.path=None;lock.value=False;self.bare=None
        self.frame={};self.bad={};self.bad_point={};self.arrows={}
        arms=[];ends=[];rows=[];result=None;details={}
        notes=[];strip_issue=''
        self.axis_notes=[];root_modes={};root_errors=[]
        try:
            ends=[self.refs[k][1] if k in self.refs else None for k in 'AB']
            for side,port in zip('AB',ends):
                if port:
                    count=len(p.core_keys(dict(cable_type=cable_key(self.inputs))))
                    p.need(port['count']>=count,f'{side} 端不足 {count} 孔，請換接頭。')
            if draft_mode and self.draft and key in ('endA','endB'):
                self.last42=smooth.points(self.draft,ends)
                self.active42=not g('tails42').children.itemById('old42').value
            if draft_mode and self.active42 and self.draft and not lock.value:
                if self.last42 is None:self.last42=smooth.points(self.draft,ends)
                if key not in ('redraw','roundPath','spread42','editLocation29') and not point_picker(key):
                    self.preview42=None;self.hit42=None
                if not self.seam_edit28:
                    tails42.controls(self,key,C)
                    tails42.live_r(self)
            if draft_mode:
                arms,extra=self.edit_draft(key,ends,rows)
            else:
                extra=None
                for k in 'ab':
                    port=ends['ab'.index(k)]
                    if not f('sketch'+k).value:f('sketch'+k).value=True
                    info=self.sketch(k,key,port)
                    f('sketch'+k).isVisible=False
                    f('alignFold'+k).isVisible=False
                    f('cutFold'+k).isVisible=False
                    f('foldDepth'+k).isVisible=False
                    f('firstOn'+k).isVisible=False
                    f('run'+k).isVisible=bool(info and info[0]==info[1])
                    if not info:
                        cuts.aim_controls(f,k,None)
                        continue
                    pts,idx=self.nodes[k]
                    if idx==0:root_modes[k]='ray' if len(pts)==1 else 'point'
                    l,u,s=pts[0]
                    drift=math.hypot(l,s)
                    if u<1:
                        root_errors.append(f'{k.upper()} 第一段 U {u:.3f} mm'+(' 反向' if u<0 else ' 不足')+'，請沿出線軸拉到至少 1 mm。')
                    if drift>.05+1.e-10:
                        root_errors.append(f'{k.upper()} 第一段側偏 {drift:.4f} mm，請按「對正 {k.upper()} 第一段」，保留 U {u:.3f} mm。')
                    base=pts[-2] if len(pts)>1 else [0.,0.,0.]
                    delta=p.sub(pts[-1],base)
                    length=math.hypot(*delta)
                    if len(pts)==1:axis=[0.,1.,0.];length=max(0.,pts[0][1])
                    elif length>1e-6:axis=p.unit(delta)
                    elif len(pts)>1:
                        prev=pts[-3] if len(pts)>2 else [0.,0.,0.]
                        axis=p.cut_frame(dict(cut=base,via=[prev],**self.spec(self.dirs[k][-2])))[2] if math.dist(prev,base)>1e-6 else [0.,1.,0.]
                    else:axis=[0.,1.,0.]
                    if idx==len(pts)-1:
                        ray=f('run'+k)
                        if key!='run'+k or k not in self.rays:
                            self.rays[k]=(base[:],axis)
                            origin=cuts.world(port,base,True)
                            p.need(ray.setManipulator(C.Point3D.create(*(v/10 for v in origin)),C.Vector3D.create(*cuts.world(port,axis))),'長度箭頭未定位。')
                            if abs(ray.value*10-length)>1e-7:ray.value=length/10
                    arm=[[port['center'],port['exit']]]
                    for i,at in enumerate(pts):
                        spec=self.spec(self.dirs[k][i])
                        if i+1<len(pts):delta=p.sub(pts[i+1],at)
                        else:delta=p.sub(at,pts[i-1] if i else [0,0,0])
                        if p.dot(delta,delta)<1e-10:delta=[0.,1.,0.]
                        guide=dict(cut=at,via=[p.sub(at,delta)],**spec)
                        vec=cuts.world(port,p.cut_frame(guide)[2])
                        pos=cuts.world(port,at,True)
                        # A construction ray along the next segment describes a
                        # corner, not a demand to pass through its sharp vertex.
                        rounded=i+1<len(pts) and math.hypot(*delta)>1e-6 and p.dot(vec,cuts.world(port,p.unit(delta)))>1-1e-8
                        arm.append([pos,vec if i>0 and spec and not rounded else None])
                        if i==idx:
                            cuts.aim_manipulators(C,f,k,port,guide,self.handles,True)
                            if spec or i==len(pts)-1:self.arrows[k]=(pos,vec)
                    arms.append(arm)
                cuts.controls(self.inputs,C,ends,self.handles,f=f,quick=True,root_modes=root_modes)
                rows.extend(self.axis_notes)
                if root_errors:raise ValueError(' '.join(root_errors))
                for k in 'ab':f('cutDir'+k).isVisible=False
            if key=='roundPath':
                if self.active42:p.need(fixed,'請按重新預覽，再固定主路徑。')
                p.check_cable(cable_key(self.inputs))
                p.need(len(arms)==2,'請先選兩端板座。')
                p.need(math.dist(ends[0]['center'],ends[1]['center'])>1.,'請選兩個不同板座。')
                p.need(not trial or (fixed and draft_mode and not manual_bare),'緊彎試畫請用固定草稿及有外皮模式。')
                cap=float(g('layoutCap').value) if trial and g('layoutCap').value.strip() else None
                p.need(cap is None or 1<=cap<=50,'試畫圓角上限請留空或輸入 1–50 mm。')
                flat=self.flat_choice()
                p.need(not flat or cap,'水平 2 mm 請填其他彎圓角，並將該端轉折設為 1.65 mm。')
                if self.active42:
                    p.need(key=='roundPath' and (self.preview42 or self.loaded_draft),'請先重新預覽。')
                    self.path=tails42.calculate(self)
                    p.need(not self.preview42 or self.path['parts']==self.preview42['parts'],'端點已變，請重新預覽。')
                    self.last42=self.path['path'];self.preview42=None
                else:self.path=self.calc.solve(dict(side='skeleton',flat_end=flat,kc_sample=sample,layout_cap=cap,arms=arms,draft_points=extra,flex=float(options.fields(self.inputs).itemById('flex').value),jacket_r=float(options.fields(self.inputs).itemById('min_r').value),static_fit=g('quickStatic').value))
                if sample and cap is None and self.path.get('compact'):
                    reason=self.path.get('reason','')
                    self.path=None
                    raise ValueError('樣品不自動縮小圓角。請指定試畫圓角並檢查過渡段。'+reason)
                if cap is not None:self.path=dict(self.path,trial_cap=cap)
                self.path_ends=ends
                self.fixed_mode=fixed
                self.base_path=self.path
                self.trial_saved=trial
                if self.local_specs:
                    self.path=end_editor.combine(self,self.local_specs)
                if not fixed and self.draft:
                    self.draft_dirty=True
                    self.draft_fields()('draftStatus').text='自動試算未存，請確認剝長後更新。'
                lock.value=True
            if self.path:
                if self.path.get('continuous_u'):rows.append('已採用連續 U 彎；兩端仍沿原出線軸。')
                result=dict(path=self.path['path'],via=[])
                rows.append(f"中心線 {self.path['length']:.3f} mm。"+('保留兩端已確認的位置和出線方向。' if self.active42 else '尖角以同側圓角取代，接合方向依最後兩段自動推算。'))
                ar,br=self.path['roots']
                rows.append(f'根部直出 A {ar:.2f}、B {br:.2f} mm。'+('水平端理想零直出，另一端至少 1 mm。' if self.flat_choice() else '至少 1 mm。'))
                if lock.value:
                    if manual_bare and not self.bare and (fixed or key!='roundPath'):
                        raise ValueError('已指定全剝。請解鎖取消全剝，或按舊版全剝示意。')
                    if key=='roundPath' and not fixed:
                        error='中段外被｜在每端 14–100 mm 的試算範圍，未找到長度至少 10 mm 的連續合格外被區間。'
                        if manual_bare:error='已指定原外皮全剝。'
                        first_error=None
                        for a,b in ([] if manual_bare or self.path['compact'] else self.path['pairs']):
                            g('stripa').value=str(a);g('stripb').value=str(b)
                            try:
                                rq,refs=self.path_entry(app)
                                self.calc.solve(dict(side='window',job=rq))
                            except ValueError as exc:
                                if isinstance(exc,diag.Fault):raise
                                error=str(exc)
                                if first_error is None:first_error=error
                                continue
                            if first_error:rows.append('15／15 未通過，已延長。'+first_error)
                            rows.append(f'自動剝除 A {a:g}、B {b:g} mm，可微調。')
                            break
                        else:
                            g('stripa').value='15';g('stripb').value='15'
                            rq,refs=self.path_entry(app)
                            if self.path['compact']:
                                rq['cfg']['compact_illustration']=True
                                error=self.path['reason']
                            try:bare_view=self.calc.solve(dict(side='bare',job=rq))
                            except ValueError as exc:
                                if isinstance(exc,diag.Fault):raise
                                if rq['cfg'].get('flex',6.)!=6. or rq['cfg'].get('compact_illustration'):
                                    lock.value=False
                                    raise ValueError(error.rstrip('。')+'。散線示意未通過。'+str(exc)) from exc
                                rq['cfg']['compact_illustration']=True
                                error=error.rstrip('。')+'。全散線｜'+str(exc)
                                try:bare_view=self.calc.solve(dict(side='bare',job=rq))
                                except ValueError as second:
                                    lock.value=False
                                    raise ValueError(error.rstrip('。')+'。短彎示意仍未通過。'+str(second)) from second
                            self.bare=(rq,bare_view,error)
                    if not self.bare:self.slack_ready=True
                    if self.bare:
                        rq,view,reason=self.bare
                        current,_=self.path_entry(app)
                        if view.get('compact'):current['cfg']['compact_illustration']=True
                        p.need(current==rq,'端點變動，請重新接合。')
                        if view.get('compact'):
                            rows.append('短彎走線示意：未驗證單芯 6 mm 試算值，不允許生成正式線束。'+reason)
                        elif manual_bare:rows.append('已指定原外皮全剝。')
                        else:rows.append('目前這條路徑未找到可保留外皮段。'+reason)
                        mode=f"熱縮示意 {view['sleeve']['length']:.3f} mm" if 'sleeve' in view else '全散線示意（無套管）'
                        rows.append(f"{mode}，原外被 0 mm，最小淨距下界 {view['gap']:.3f} mm。非交廠成品。")
                        rows.append('逐芯長 mm  '+' / '.join(f'{x:.2f}' for x in view['lengths']))
                        rows.append('改剝長會返回外皮試算。全剝示意不採用剝長。')
                        if key=='bareStep':rows.append('已回讀 '+export_bare(rq,view))
                    else:
                        rq,refs=self.path_entry(app)
                        cfg=rq['cfg']
                        p.need(not manual_bare,'請解鎖後改用全剝示意。')
                        remain=self.path['length']-cfg['a']-cfg['b']
                        if getattr(self,'fixed_mode',False):
                            rows.insert(0,'骨架已鎖，可存草稿。15/15 僅經驗初值；散線及剝口未經實測。')
                            compare=bool(draft_mode and (trial or not self.path['compact']))
                            report=self.calc.solve(dict(side='stations',parts=self.path['parts'],cuts=[cfg['a'],cfg['b']],limit=p.jacket_limit(cfg)))
                            result['via']=report['cuts']
                            for side,pt,port in zip('AB',report['cuts'],ends):
                                anchor=self.local_specs.get(side,{}).get('join',p.sub(pt,port['center']))
                                self.local_joins[side]=anchor
                                xyz=', '.join(f'{x:.3f}' for x in anchor)
                                end_editor.fields(self,side)('Help').text=f'一般走線免填。首段與接回距離控制兩端切線，R 是此端圓角，均以 mm 計。以本端出口為零，沿組立 XYZ，固定接回點 {xyz}。中間點填 X,Y,Z；X,Y,Z。'
                            notes=list(report['notes'])
                            self.stationPeak50=report.get('peak')
                            p.need(trial or not self.path['compact'],'短彎僅供路徑檢視，請解鎖拉開彎道。'+self.path.get('reason',''))
                        p.need(remain>0,'兩端剝除範圍重疊或倒置。')
                        issues=[]
                        for k in 'ab':
                            mm=cfg[k]
                            if not 14<=mm<=100:
                                bound='至少 14' if mm<14 else '最多 100'
                                issues.append(f'{k.upper()} 端 {mm:g} → {bound} mm（差 {abs(mm-(14 if mm<14 else 100)):g}）')
                        if issues:
                            strip_issue='請改外被剝長｜'+'；'.join(issues)+'。'
                            raise ValueError(strip_issue)
                        rows.append(f'外被長 {remain:.3f} mm。剝除量沿鎖定路徑量取。')
                        v=self.calc.solve(dict(side='window',job=rq))
                        compare=False
                        p.need(abs(v['total']-self.path['length'])<1.e-6,'中心線長度變更，請重新確認。')
                        rows.append(v['bundle_note'])
                        details=dict(zip('ab',v['guide_details']))
                        for end,tail in details.items():
                            lens=[c['length'] for c in tail['cores']]
                            if len(lens) in (6,10):rows.append(f'{end.upper()} 端 {len(lens)} 芯露芯模型長差 {max(lens)-min(lens):.3f} mm（最長減最短）。')
                            for core in tail['cores']:
                                if 'extra' in core:
                                    rows.append(f"{end.upper()} 第 {core['pin']} 孔增加 {core['extra']:.3f} mm，解絞保守上界 {core['free_length']:.3f} mm。")
                        if not getattr(self,'fixed_mode',False):result=v
                        self.verified=(rq,refs,v)
                        if self.fixed_mode:self.last_window=(self.preview_key(rq,refs),(cfg['a'],cfg['b']))
                else:rows.append('先確認藍線，再勾選鎖定中心線。')
            elif draft_mode:
                if arms and not self.active42:rows.append('拖箭頭移動選取點。選 A 或中間點後可在下一段加點。草稿未檢查彎曲或干涉。')
            else:rows.append('第一段沿出線軸拉長至少 1 mm。轉角度環選下一段方向，按「定住末端，接下一段」再拉。兩端靠近後按「接起來」。')
        except Exception as e:
            if draft_mode and 'draft' in self.frame:
                import re
                match=re.search(r'轉折 (\d+)',str(e))
                if match:self.bad['draft']=int(match.group(1))
                if key=='roundPath' and not (fixed and self.path):lock.value=False;self.path=None;self.bare=None
            issue=getattr(e,'route_issue',None)
            show_issue=issue and self.active42 and self.path
            if show_issue:
                self.hit42=[issue['point']]
            elif self.active42 and self.path:
                for name,c in self.path['parts']:
                    if name in str(e):
                        if self.stationPeak50 and '中段外被' in str(e):self.hit42=[self.stationPeak50['point']]
                        else:self.hit42=list(tails42.sample(c))
                        break
            if self.path and getattr(self,'fixed_mode',False):
                rows.sort(key=lambda t:0 if ' 未達；' in t else 1 if '中心線取樣 R' in t else 2)
            if sample and '實體曲線未能確認 R' in str(e):
                rows.insert(0,'請解鎖，把受限轉折的相鄰段拉開並增大指定圓角；只加長遠端尾段無法放大此彎。')
            if compare and isinstance(e,ValueError) and not isinstance(e,diag.Fault):
                self.verified=None
                try:
                    found,reason=self.compare_window(rq,refs)
                    if found:
                        view,rep=found
                        details=dict(zip('ab',view['guide_details']))
                        result['via']=rep['cuts']
                        for side,pt,port in zip('AB',rep['cuts'],ends):
                            self.local_joins[side]=self.local_specs.get(side,{}).get('join',p.sub(pt,port['center']))
                            if side not in self.local_specs:
                                xyz=', '.join(f'{x:.3f}' for x in self.local_joins[side])
                                end_editor.fields(self,side)('Help').text=f'暫定接回點 {xyz} mm。相對本端出口，組立 XYZ；一般免填。'
                        a,b=self.comparison
                        notice=f'僅對照｜暫定剝長 A {a:.4f}、B {b:.4f} mm，雙端六芯及外皮試算通過。輸入未改，禁止生成。'
                        notes=['以下為暫定剝長的轉折資料。']+rep['notes']
                    else:notice='未找到合格對照，僅骨架。'+reason
                except Exception as err:
                    self.comparison=None
                    notice='對照未完成。'+str(err)
            if not strip_issue:
                native_range='invalid parameter value' in str(e).lower() and 'value range' in str(e).lower()
                stage_hint=(' Fusion 控制項範圍錯誤，未確認是否有彎曲問題。' if native_range else ' 請核對受限區段。' if self.path else ' 請調整轉折或回上一步。')
                rows.insert(0,'尚未通過｜'+('目前輸入 A/B %s/%s mm｜'%(g('stripa').value,g('stripb').value) if self.fixed_path() else '')+str(e)+stage_hint)
                if show_issue:
                    from .route_issue import issue_caption
                    rows[0]+='\n'+issue_caption(issue)
                if notes and any(' 未達；' in n for n in notes):
                    rows.insert(1,next(n for n in notes if ' 未達；' in n))
        lock.isEnabled=bool(self.path) and not self.local_specs
        for side in 'AB':
            group=g('local'+side)
            visible=bool(self.step==2 and side==self.step_side and self.path and lock.value and draft_mode and self.fixed_mode and not self.bare and not manual_bare)
            if visible!=group.isVisible:
                group.isVisible=visible
                if visible:group.isExpanded=False
        if self.local_specs:
            rows.insert(0,'已套用 '+','.join(self.local_specs)+' 端。調剝長只移分界。重畫主路徑前，請逐端預覽恢復原路並套用。')
        locked=bool(self.path and lock.value)
        for k in 'ab':
            g('strip'+k).isVisible=locked and (self.step==3 or not self.fixed_path())
            g('preset'+k).isVisible=locked and (self.step==3 or not self.fixed_path())
        g('slackTest').isVisible=False
        g('bareStep').isVisible=bool(locked and self.bare)
        if locked:rows.append(('零外皮示意' if self.bare else '中段僅建外被，兩端逐芯')+'｜每兩芯示意配對，絞距約 32 mm，非原廠規格。')
        f('cutReport').text='\n'.join(k.upper()+' 逐芯模型長 mm  '+'  '.join(f"{c['length']:.2f}" for c in v['cores']) for k,v in details.items())
        if locked and (details or self.bare):self.frame={};self.arrows={}
        g('cutGuides').isVisible=not draft_mode and not locked
        g('draftPanel').isVisible=draft_mode and self.draft is not None and not locked
        g('legacyArms').isVisible=not locked
        g('freezePath').isEnabled=not locked and len(self.refs)==2
        g('roundPath').isEnabled=not trial and not locked and len(self.refs)==2
        g('layoutMode').isEnabled=not (locked and sample) and not self.local_specs
        g('smoothLocks').isVisible=draft_mode and self.draft is not None and not locked
        g('flatEnd').isVisible=sample
        g('flatEnd').isEnabled=not locked
        g('fit5').isVisible=sample
        g('kcFit').isVisible=trial
        g('kcFit').isEnabled=not locked
        g('layoutR').isVisible=trial and not sample
        g('layoutCap').isVisible=trial and not locked
        g('layoutExport').isVisible=trial
        g('layoutExport').isEnabled=trial and bool(self.verified)
        self.draft_fields()('draftQueue').isEnabled=not trial
        if sample:
            rows.append('請先解鎖再換模式。樣品有填圓角時，每彎按指定名義 R 檢查，空間不足不縮小。')
            rows.append('KC 靜態觀察，未核料批。露芯及剝口在彎處曾貼內模 R1.5；僅假設單芯 Ø0.70 接觸，逐芯試算 1.85。帶皮 R5／ㄇ 曾貼合，另勾貼模才改用中心 7.05，建議骨架名義 7.3 起再驗。S 偏移及疲勞未驗。')
            rows.append('水平外包約 2、垂直約 7 mm，非 R。單層厚 0.7 則中心約 1.65；未驗真實殼體。除水平試畫指定端外，根段仍需 1 mm。收攏約 4、單視寬約 2.2，未當束徑。')
        if trial:rows.insert(0,'⚠ 緊彎試畫，禁止製造。露芯試算 R '+('1.85（KC 樣品假設）' if sample else g('layoutR').value)+' mm；無整機避障。'+('可建立試畫元件或另存試畫 STEP。' if self.verified else '尚不可生成。'))
        elif self.verified:rows.insert(0,'幾何初檢完成，可排入。STEP 與製造性尚未驗證。')
        if sample and g('fit5').value:rows.insert(0,'靜態限定｜外皮 R5 接觸，Ø4.10 假設，中心至少 7.05 mm。')
        if sample and g('flatEnd').value.strip():
            rows.insert(0,'水平端理想試畫，禁止製造。該端轉折設 1.65 mm，彎向垂直孔排，剝長 ≥20。外包 2，內 R1.30、中心 R1.65，未達內 R1.5，未驗殼體。')
        if strip_issue:rows.insert(0,('試畫禁製造｜' if trial else '')+strip_issue)
        if notice:
            rows.insert(1,notice)
            if self.comparison:
                self.compare_stamp=(self.preview_key(rq,refs),cfg['a'],cfg['b'])
                g('acceptCuts').isVisible=True
        panel=g('stationGroup')
        panel.isVisible=bool(locked and notes)
        panel.children.itemById('stationText').text='\n'.join(notes+rows) if self.fixed_path() else ''
        if self.fixed_path():
            if self.verified:
                rows=['雙端預覽通過。外被長 %.2f mm。'%(self.path['length']-cfg['a']-cfg['b'])]
                if trial:rows.insert(0,'緊彎試畫，禁止製造。')
            else:
                issue=next((t for t in rows if t.startswith('尚未通過｜')),None)
                if not strip_issue and issue:rows=[issue]+([notice] if notice else [])
                elif strip_issue:rows=rows[:2]
            material=cable_key(self.inputs)
            if self.path.get('route_material')==material and material in p.ROUTE_R_PROFILES:
                rr,jr=p.route_r(material,float(options.fields(self.inputs).itemById('flex').value),float(options.fields(self.inputs).itemById('min_r').value))
                rows.append(f'靜態配線 R：散線 {rr:g}／外被 {jr:g} mm（{p.ROUTE_R_PROFILES[material][2]}）。')
            self.flow_result='\n'.join(rows)
        g('routeOptions').isVisible=not locked
        if self.active42 and self.draft and not locked and draft_mode and len(self.refs)==2 and 'draft' in self.frame:
            if self.seam_edit28:
                edited=tails42.edit_parts28(self)
                result=dict(path=[q for _,c in edited for q in tails42.sample(c)],via=[])
                rows.insert(0,'黃線為所選段。拖移 XYZ 或調起彎切線長；調整後先預覽，再到③重驗。' if getattr(self,'end55sel',None) else '可選端部轉折，或在建議曲線上放拖點。修改後須重驗。')
            if key=='join42' and len(arms)==2:
                try:
                    p.need(all(self.done43),'請先按 A 完成及 B 完成，再生成路徑預覽。')
                    self.preview42=tails42.calculate(self)
                except Exception as exc:
                    rows.insert(0,'接線失敗，保留尾端。'+str(exc))
                    try:
                        for name,c in (tails42.edit_parts28(self) or tails42.parts(self)):
                            if name in str(exc):self.hit42=list(tails42.sample(c));break
                    except Exception:pass
            lens=[]
            for i in range(2):
                if self.seam_edit28:
                    mid=self.seam_edit28[1]
                    span=edited[:mid[0]] if i==0 else edited[mid[-1]+1:]
                    q=[v for _,curve in span for v in tails42.sample(curve)]
                else:q=tails42.trace(self,i)
                lens.append(sum(math.dist(x,y) for x,y in zip(q,q[1:])))
            msg='編輯中，尚未重驗。' if self.seam_edit28 else '中段未驗｜固定 A、B 兩端後，按「生成路徑預覽」。'
            if self.preview42:
                old=self.frame['draft'][0]
                n=self.preview42['length']
                msg=f'青綠候選 {n:.2f} mm，較折線 {n-sum(math.dist(x,y) for x,y in zip(old,old[1:])):+.2f} mm。可先固定草稿；小彎留到整段順線或生成前檢查。'
            rows.insert(1 if rows and ('失敗' in rows[0] or '尚未' in rows[0]) else 0,msg+f' {self.focus42}｜端段 A {lens[0]:.1f}、B {lens[1]:.1f} mm（示意）。')
            if self.reroute48 and not self.preview42:
                rows.insert(0,'出線已順線。可用新尾端直接接合，或先插入新的中間點。'+('舊點暫存，可另按恢復。' if self.vias48 else ''))
        self.draw(app,d,details,result,{})
        summary.text='\n'.join(rows)

    def finalize(self,app):
        p.need(self.seamOffer50 is None,'請先採用或取消候選路徑。')
        e=self.path_entry(app,True)
        p.need(not self.closed and self.verified and self.verified[:2]==(e['request'],e['tokens']),
               '請先確認最新版的完整預覽，再生成整條線。')
        data=self.verified[2]
        e['preview']=data['path']
        e['guide_preview']=data['guide_details']
        if 'layout_r' in e['request']['cfg']:e['static_only']=True
        return e

    def draw(self,app,d,details,result,markers):
        F=m.F
        g=self.group
        if g is None or not g.isValid:
            self.pool=[]
            if not details and not markers and not self.frame and not result:return
            g=d.rootComponent.customGraphicsGroups.add()
        for label in getattr(self,'labels42',{}).values():
            if label.isValid:label.isVisible=False
        for line,_ in self.pool:
            if line.isValid:line.isVisible=False
        p.need(g is not None and g.isValid,'無法建立分段預覽')
        self.group=g
        g.isSelectable=g.isChildrenSelectable=False
        def lines(pts,rgb,strip=False):
            coords=F.CustomGraphicsCoordinates.create([v/10 for q in pts for v in q])
            for line,kind in self.pool:
                if kind==strip and line.isValid and not line.isVisible:
                    line.coordinates=coords
                    break
            else:
                line=g.addLines(coords,[],strip,[])
                self.pool.append((line,strip))
            line.isVisible=True
            p.need(line is not None,'無法繪製分段預覽')
            line.weight=3 if strip else 2
            line.color=F.CustomGraphicsSolidColorEffect.create(C.Color.create(*rgb,255))
        if self.active42 and self.draft and not self.inputs.itemById('lockCurve').value and len(self.refs)==2 and all(self.refs[k][1]['count']>=6 for k in 'AB'):
            try:
                if not self.seam_edit28:tails42.render(self,lines)
            except ValueError as exc:
                self.preview42=None;self.verified=None
                self.inputs.itemById('flowStatus').text=str(exc)
            if not self.seam_edit28:tails42.labels(self,C,F,g)
        elif self.active42 and self.hit42:
            if len(self.hit42)==1:
                q=self.hit42[0]
                lines([p.add(q,axis,j) for axis in ((1,0,0),(0,1,0),(0,0,1)) for j in (-1.5,1.5)],(255,35,45))
            else:lines(self.hit42,(255,35,45),True)
        if self.seam_edit28 and not self.fixed_path():
            mid=self.seam_edit28[1]
            pick=min(self.segment43,len(mid)-1)
            c=tails42.edit_parts28(self)[mid[pick]][1]
            if getattr(self,'end55sel',None):
                c=end_tune55.oriented(tails42.edit_parts28(self),self.end55sel)[0]
            lines(list(tails42.sample(c)),(245,225,70),True)
            t=(.25,.5,.75)[self.inputs.itemById('draftPanel').children.itemById('editLocation29').selectedItem.index]
            q=tails42.point(c,t)
            lines([p.add(q,axis,j) for axis in ((1,0,0),(0,1,0),(0,0,1)) for j in (-1.,1.)],(255,224,70))
        if self.seamOffer50:
            offer=self.seamOffer50
            color=(255,165,40) if offer['opt'].get('partial') else (40,235,190)
            if offer['opt'].get('drift'):
                compare_overlay.draw(lines,self.path['path'],offer['opt']['path'],offer['opt']['drift'])
            else:lines(offer['opt']['path'],color,True)
            seam_marks=[] if offer['opt'].get('whole') else [(offer['before'],(255,63,73))]
            if not (offer['opt'].get('core_fix') or offer['opt'].get('partial')):seam_marks.append((offer['opt']['after'],color))
            for station,rgb in seam_marks:
                q=station['point']
                lines([p.add(q,axis,j) for axis in ((1,0,0),(0,1,0),(0,0,1)) for j in (-1.5,1.5)],rgb)
        for q,v in self.arrows.values():
            tip=p.add(q,v,5.)
            lateral=max((p.cross(v,a) for a in ((1,0,0),(0,1,0),(0,0,1))),key=lambda w:p.dot(w,w))
            base=p.add(tip,v,-1.)
            lines([q,tip,p.add(base,lateral,.6),tip,p.add(base,lateral,-.6)],(245,225,70),True)
        for side,(pts,idx) in self.frame.items():
            for i,(a,b) in enumerate(zip(pts,pts[1:]),1):
                if side=='draft':
                    if self.active42 and self.bad.get(side)!=i and len(pts)==4 and self.last42:continue
                    color=(255,157,54) if i==1 else (64,172,255) if i==len(pts)-2 else (195,136,252)
                    if not self.seam_edit28 and math.dist(a,b)>1.e-7:lines([a,b],(160,125,225),True)
                    if i<len(pts)-1:
                        if self.bad.get(side)==i:color=(255,45,45)
                        lines([p.add(b,ax,s) for ax in ((1,0,0),(0,1,0),(0,0,1)) for s in (-1.6,1.6)],color)
                        if i==idx:
                            lines([p.add(b,ax,2.) for ax in ((1,0,0),(0,1,0),(-1,0,0),(0,-1,0),(1,0,0))],(80,255,140),True)
                    continue
                rgb=(255,60,60) if i==self.bad.get(side) else (172,96,245) if i<len(pts)-1 else (85,205,122)
                if math.dist(a,b)>1e-7:lines([a,b],rgb,True)
                lines([p.add(b,ax,s) for ax in ((1,0,0),(0,1,0),(0,0,1)) for s in (-1.,1.)],(90,255,162) if i==idx and side not in self.bad else rgb)
            if side in self.bad_point:
                q=self.bad_point[side]
                lines([p.add(q,ax,s) for ax in ((1,0,0),(0,1,0),(0,0,1)) for s in (-1.25,1.25)],(255,54,54))
        if result:
            if not (self.seamOffer50 and self.seamOffer50['opt'].get('drift')):lines(result['path'],(13,184,221),True)
            for q in result['via']:
                lines([p.add(q,ax,k) for ax in ((1,0,0),(0,1,0),(0,0,1)) for k in (-1.,1.)],(13,184,221))
        code=cable_key(self.inputs)
        defaults=p.default_colors(code)[:len(p.core_keys(dict(cable_type=code)))]
        palette=defaults
        try:
            colors=self.inputs.itemById('custom').children.itemById('palette').value
            parsed=tuple(v.strip().lstrip('#').upper() for v in colors.replace('，',',').split(','))
            if code!='28-6P' and len(parsed)==len(defaults) and all(len(v)==6 and len(bytes.fromhex(v))==3 for v in parsed):
                palette=parsed
        except (ValueError,AttributeError):pass
        def core_rgb(i):
            p.need(0<=i<len(palette),f'預覽芯線數與線材不符：第 {i+1} 芯，設定 {len(palette)} 芯。')
            return tuple(bytes.fromhex(palette[i]))
        if self.bare and self.inputs.itemById('lockCurve').value:
            for outline in self.bare[1].get('sleeve',{}).get('lines',[]):lines(outline,(120,200,255))
            for i,wire in enumerate(self.bare[1]['paths']):
                lines(wire,core_rgb(i),True)
        for k,tail in details.items():
            rgb=COLORS[k]
            for i,c in enumerate(tail['cores']):
                lines(c['path'],core_rgb(i),True)
            q=tail['cut']
            f=cut_fields(self.inputs)
            if tail.get('tangent') and (f('cutFold'+k).value or f('cutDir'+k).selectedItem.index or f('aimOn'+k).value or tail.get('fan')):
                d=tail['tangent']
                end=p.add(q,d,5.)
                side=max((p.cross(d,axis) for axis in ((1,0,0),(0,1,0),(0,0,1))),
                         key=lambda v:p.dot(v,v))
                base=p.add(end,d,-1.8)
                lines([q,end,p.add(base,side,.8),end,p.add(base,side,-.8)],rgb,True)
            lines([p.add(q,ax,s) for ax in ((1,0,0),(0,1,0),(0,0,1)) for s in (-1.5,1.5)],rgb)
            candidates=[c for c in tail['cores'] if c.get('radius_point') and c.get('radius') is not None]
            if candidates:
                worst=min(candidates,key=lambda c:c['radius'])
                flex=float(options.fields(self.inputs).itemById('flex').value)
                if worst['radius']<flex:
                    q=worst['radius_point']
                    lines([p.add(q,ax,s) for ax in ((1,0,0),(0,1,0),(0,0,1)) for s in (-.9,.9)],(255,54,54))
        for k,(q,axes) in markers.items():
            points=[p.add(q,v,1.) for v in (axes[0],axes[1],[-x for x in axes[0]],[-x for x in axes[1]])]
            lines([*points,points[0]],COLORS[k],True)
        app.activeViewport.refresh()

    def witness_action(self,key):
        import tempfile,os,subprocess,json,uuid
        from pathlib import Path
        w=self.inputs.itemById('witness').children.itemById
        mode=w('witMode').selectedItem.index
        note=w('witNote')
        if key=='witMode':
            for k in ('witD','witPitch','witInside'):w(k).value=''
        w('witD').isVisible=mode!=0
        w('witPitch').isVisible=mode in (2,3)
        w('witInside').isVisible=mode==4
        label=('三對水平零直出，Ø0.70、孔距 1.25，無殼體' if mode==0 else
               ('六對十二芯，料號／AWG 未核' if mode!=5 else '三對')+
               ('。填單芯含絕緣外徑及實際平排節距' if mode in (2,3) else '。填實測圓外皮直徑')+
               ('；U 為假設半圓，照片半徑未知' if mode==4 else ''))
        note.text=label+'。獨立試片，無板座，禁止製造。'
        if key!='witSave':return
        try:
            job=dict(mode=mode,diameter=w('witD').value,inside=w('witInside').value,pitch=w('witPitch').value)
            with tempfile.TemporaryDirectory() as td:
                tmp=Path(td)
                (tmp/'input.json').write_text(json.dumps(job),'utf8')
                exe=p.runtime_python()
                result=subprocess.run([str(exe),'-I','-B','-X','utf8',str(p.HOME/'engine'/'witness.py'),td],cwd=td,creationflags=subprocess.CREATE_NO_WINDOW,capture_output=True,timeout=90,encoding='utf8')
                p.need(result.returncode==0,result.stderr[-320:])
                data=json.loads((tmp/'result.json').read_text('utf8'))
                folder=Path.home()/'Documents'/'HarnessLite-Static-Only'
                folder.mkdir(exist_ok=True,parents=True)
                dst=folder/f"STATIC-NOT-FOR-MANUFACTURE-{data['pairs']}PAIR-WITNESS-{uuid.uuid4().hex}.step"
                with dst.open('xb') as out:out.write((tmp/'trial.step').read_bytes())
                note.text+=f"回讀 {data['bodies']} 體，內 R {data['inside']:g}、中心 R {data['center']:g}、外包 {data['outer']:g} mm。{dst}"
        except Exception as exc:note.text+='請核對本工位尺寸。'+str(exc)

    def turn_action(self,key):
        g=self.inputs.itemById
        t=g('turnPanel').children.itemById
        app=C.Application.get()
        d=m.ready(app,self.doc)
        p.need(self.draft and len(self.refs)==2 and not g('lockCurve').value and not g('legacyArms').value,'先選好兩端並保持主路徑未鎖定。')
        if key=='turnNo' or key=='turnEnd':
            self.turn=None
            t('turnDir').listItems.item(0).isSelected=True
            self.draw(app,d,{},None,{})
            g('summary').text='原路徑保留。請選方向或點模型頂點。'
            return
        ends=[m.rim.locate(self.refs[k][0])[1] for k in 'AB']
        p.need(ends==[self.refs[k][1] for k in 'AB'],'接頭已移動，請重選。')
        if key=='turnYes':
            p.need(self.turn and self.turn[0]==self.draft,'原稿已變，請重試。')
            self.history27.append(deepcopy(self.draft))
            del self.history27[:-64]
            self.draft=self.turn[1]
            self.turn=None
            t('turnDir').listItems.item(0).isSelected=True
            self.draft_dirty=True
            self.verified=self.batch_entries=None
            self.draft_fields()('draftBatch').value=False
            self.draft_fields()('draftStatus').text='已採用首彎，尚未儲存。請更新並重新排入。'
            self.path_update('draftMove',app,d,g('summary'))
            return
        if key=='turnPick' and not t(key).selectionCount:return
        if key not in ('turnDir','turnPick'):return
        self.turn=None
        self.draw(app,d,{},None,{})
        roots,extra,_=deepcopy(self.draft)
        p.need(len(extra)<4,'最多四個中間點。請拖動既有點或先刪除一點。')
        p.need(not any(c.isdigit() for c in g('smoothLocks').value),'新增會變更編號，請先解除數字鎖點。')
        i=t('turnEnd').selectedItem.index
        e=ends[i];side='AB'[i]
        origin=p.add(e['center'],e['exit'],roots[i])
        right=p.unit(e['row']);up=p.unit(p.cross(e['exit'],right))
        axes=[right,[-v for v in right],up,[-v for v in up]]
        if key=='turnPick':
            pick=t(key)
            try:delta=p.sub(m.xyz(pick.selection(0).entity.geometry),origin)
            finally:pick.clearSelection()
            weights=[p.dot(delta,v) for v in axes]
            j=max(range(4),key=weights.__getitem__)
            p.need(weights[j]>.01,'頂點位在出線軸上。請點側向頂點。')
            t('turnDir').listItems.item(j+1).isSelected=True
        else:
            j=t(key).selectedItem.index-1
            if j<0:return
        old=smooth.points(self.draft,ends)
        span=math.dist(origin,old[-3] if i else old[2])
        length=min(24.,max(4.,span*.4))
        extra.insert(len(extra) if i else 0,p.add(origin,axes[j],length))
        candidate=(roots,extra,len(extra)+1 if i else 2)
        self.turn=(deepcopy(self.draft),candidate)
        self.draw(app,d,{},dict(path=smooth.points(candidate,ends),via=[]),{})
        g('summary').text=f"{side} 端向{'右左上下'[j]}，青線候選 {length:.2f} mm。尚未驗 R。採用後拖綠框箭頭微調，或取消。"

    def update(self,key):
        if getattr(self,'end55busy',False):return
        if self.busy or self.painting or self.closed or key in SKIP or key in ('flowStatus','draftPanel','endStage','endAdvanced','custom','routeOptions'):return
        g=self.inputs.itemById
        if key in ('wiringTab','wiringAssembly','wiringParts','wiringHelp','wiringA','wiringB','wiringStatus'):return
        if key in ('map_a','map_b','reverse_a','reverse_b'):
            g('wiringStatus').text=''
        before=self.fixed_path()
        try:
            if key and key.startswith('end55'):
                end_tune55.handle(self,key,C)
                return
            if key=='copyIssue47':
                self.busy=True
                status=g('copyStatus47')
                try:
                    support47.clipboard(self.issue_report())
                    status.text='已複製。直接貼到對話即可。'
                except Exception:
                    status.text='剪貼簿寫入失敗，請再按一次。'
                finally:
                    status.isVisible=True
                    self.busy=False
                return
            if key=='quickSeam17':
                self.busy=True
                try:
                    p.need(self.active42 and self.draft and len(self.refs)==2 and not self.smooth47,
                           '先選兩個接頭並完成目前尾端預覽。')
                    self.quick_seam17()
                except Exception as exc:g('summary').text=seam_error(exc)
                finally:self.busy=False
                return
            if key in ('reviewBack17','reviewNext17','finishBack17'):
                if not before:return
                if key=='reviewBack17':
                    self.seamOffer50=None
                    self.update('reopen43')
                    self.inputs.tabs[0].activate()
                elif key=='reviewNext17' and self.seamOffer50 is None:self.inputs.tabs[2].activate()
                elif key=='finishBack17':self.inputs.tabs[1].activate()
                return
            if key in ('editAdopt28','editRoute28','editFinish28'):
                self.busy=True
                try:
                    if key=='editAdopt28':self.seam_action50('seamUse50')
                    self.edit_route28()
                except Exception as exc:g('summary').text=seam_error(exc)
                finally:self.busy=False
                if self.seam_edit28 and not self.fixed_path():self._update('redraw')
                return
            if key in ('seamNear39','seamTry50','seamUse50','seamDraft20','seamCancel50','seamUndo50'):
                self.busy=True
                try:self.seam_action50(key)
                except Exception as exc:g('summary').text=seam_error(exc)
                finally:self.busy=False
                return
            if self.seamOffer50 is not None:
                if key=='redraw':
                    app=C.Application.get()
                    self.draw(app,m.ready(app,self.doc),{},dict(path=self.path['path'],via=[]),{})
                    return
                self.seamOffer50=None
            if key in ('turnPanel','tails42'):return
            if key in ('handleMode49','spread42'):
                if self.active42 and self.draft and not before:self._update('redraw')
                return
            if key=='reopen43':
                if not (before and self.active42 and not self.local_specs and self.draft):return
                if self.seam50 or self.seam_edit28:
                    self.edit_route28()
                    self._update('redraw')
                    return
                self.last42=self.path['path']
                self.path=self.base_path=self.preview42=self.verified=self.hit42=None
                g('lockCurve').value=False
                self.step=1
                self.draft_dirty=True
                self._update('redraw')
                return
            if key=='use43':
                if not (self.preview42 and all(self.done43)):return
                self._update('freezePath')
                if self.fixed_path():
                    self.peel_start=(g('stripa').value,g('stripb').value)
                    self.step=3
                    self.inputs.tabs[2].isEnabled=True
                    self.inputs.tabs[2].activate()
                return
            if key and key.startswith('turn'):
                self.busy=True
                try:self.turn_action(key)
                except Exception as ex:g('summary').text='首彎未套用。'+str(ex)
                finally:self.busy=False
                return
            if self.turn:
                if key=='redraw':
                    app=C.Application.get()
                    self.draw(app,m.ready(app,self.doc),{},dict(path=smooth.points(self.turn[1],[self.refs[k][1] for k in 'AB']),via=[]),{})
                else:g('summary').text='請先採用或取消首彎候選。'
                return
            if key=='flowTools':return
            if key in ('stripa','stripb','preseta','presetb','acceptCuts') and before and self.step!=3:return
            if key in ('layoutExport','draftQueue') and before and self.step!=3:
                g('summary').text='請先進入③核對剝長。'
                return
            if key in ('flowRoute','flowEnds','flowNext','flowSide','flowResume','flowRestore'):
                if not before or self.swap_note is not None:return
                if self.pending_end:
                    if key=='flowSide':
                        self.painting=True
                        try:g('flowSide').listItems.item('AB'.index(self.step_side)).isSelected=True
                        finally:self.painting=False
                    g('summary').text=self.pending_end+' 端仍在預覽，先套用或取消。'
                    return
                g('summary').text=getattr(self,'flow_result','請重新預覽。')
                if key=='flowSide':
                    self.step_side='AB'[g(key).selectedItem.index]
                elif key=='flowRoute':self.step=1
                elif key in ('flowEnds','flowResume'):self.step=2
                elif key=='flowNext':
                    self.peel_start=(g('stripa').value,g('stripb').value)
                    self.step=3
                    self.inputs.tabs[2].isEnabled=True
                    self.inputs.tabs[2].activate()
                elif key=='flowRestore' and self.peel_start:
                    self.painting=True
                    try:g('stripa').value,g('stripb').value=self.peel_start
                    finally:self.painting=False
                    self._update('stripa')
                return
            self._update(key)
            if self.fixed_path() and (not before or key=='draftLoad'):
                self.step=3 if self.active42 and not self.local_specs else 2
                self.peel_start=None
                if self.step==3:
                    self.inputs.tabs[1].isEnabled=True
                    self.inputs.tabs[1].activate()
        finally:self.sync_flow()

    def edit_route28(self):
        g=self.inputs.itemById
        p.need(self.fixed_path() and self.active42 and not self.local_specs and not self.batch_entries,'請先固定單一路線，勿使用批次。')
        raw=g('smoothLocks').value.upper().replace('，',' ').replace(',',' ').split()
        locked=[int(t) for t in raw if t.isascii() and t.isdigit()]
        basis=tails42.edit_basis28(self.path['parts'],locked)
        index=next((i for i in range(len(basis[2])) if i+1 not in basis[3]),0)
        self.seam_edit28=basis
        end_tune55.begin(self)
        self.history27.clear()
        self.draft=(self.draft[0],deepcopy(basis[2]),index+2 if basis[2] else 0)
        self.segment43=min(index,len(basis[2]))
        self.last42=self.path['path']
        self.path=self.base_path=self.preview42=self.verified=self.hit42=None
        self.seamOffer50=self.seamUndo50=None
        g('lockCurve').value=False
        self.done43[:]=[True,True]
        self.report46={}
        self.step=1
        self.draft_dirty=True
        self.inputs.tabs[0].activate()

    def quick_seam17(self):
        g=self.inputs.itemById
        prior=list(self.done43),self.preview42,self.hit42,self.focus42
        try:
            for i in range(2):tails42.end_parts(self,i,validate=True)
            self.done43[:]=[True,True]
            self.preview42=tails42.calculate(self)
            app=C.Application.get()
            self.path_update('freezePath',app,m.ready(app,self.doc),g('summary'))
            p.need(self.fixed_path(),'無法固定草稿。請核對出線與相鄰控制點。')
        except Exception:
            self.done43[:],self.preview42,self.hit42,self.focus42=prior
            raise
        self.peel_start=(g('stripa').value,g('stripb').value)
        self.step=3
        for tab in self.inputs.tabs[1:]:tab.isEnabled=True
        self.inputs.tabs[1].activate()
        self.seam_action50('seamTry50')

    def issue_report(self):
        g=self.inputs.itemById
        f=cut_fields(self.inputs)
        opt=options.fields(self.inputs).itemById
        fields=dict(a=g('stripa').value,b=g('stripb').value,r=[opt('flex').value,opt('min_r').value])
        for k in 'ab':
            fields[k.upper()]=dict(map=f('map_'+k).value,reverse=f('reverse_'+k).value)
        fields['settings']=dict(mode=g('flowTools').selectedItem.index,layout=bool(g('layoutMode').value),
             route_algorithm='雙尾端' if self.active42 else '原有折點',
             legacy_arms=bool(g('legacyArms').value),
             wire_mm=g('custom').children.itemById('wire').value,
             jacket_od_mm=g('custom').children.itemById('od').value,
             a_b_compare_strip=getattr(self,'comparison',None),
             no_jacket=bool(g('endAdvanced').children.itemById('noJacket').value))
        texts=[g('flowStatus').text,g('summary').text,getattr(self,'flow_result','')]
        return support47.build(self,cable_key(self.inputs),fields,list(dict.fromkeys(texts)))

    def _update(self,key):
        if self.busy or self.closed or key in SKIP:return
        if self.draft and (waypoint_axis(key) or point_picker(key)):
            # Hidden/retired inputs can deliver a queued event during a switch.
            if self.fixed_path():return
            q=self.inputs.itemById('draftPanel').children.itemById(key)
            if not q or not q.isVisible:return
            if waypoint_axis(key) and (not q.isEnabled or waypoint_axis(key)[0]!=self.draft[2]):return
        if isinstance(key,str) and key.startswith('wit'):
            if key in ('witness','witNote'):return
            self.busy=True
            try:self.witness_action(key)
            finally:self.busy=False
            return
        if key in ('draftShelf','draftName','draftList','draftStatus','staticPanel','v5Note'):return
        if isinstance(key,str) and key.startswith('v5'):
            self.busy=True
            try:self.static_action(key)
            finally:self.busy=False
            return
        if key!='redraw' and getattr(self,'static_rows',None) and key not in ('draftSave','draftQueue','draftRefresh'):
            self.inputs.itemById('staticPanel').children.itemById('v5Note').text='條件可能已變，請重新比較。'
        if key in ('endA','endB') and key[-1] in self.refs:return
        if len(self.refs)==2 and key and key!='redraw' and not key.startswith('local') and self.inputs.itemById(key) is None and not any(
            self.inputs.itemById(group).children.itemById(key) for group in ('tails42','draftShelf','draftPanel','endAdvanced','cutGuides','routeOptions','custom','slackTest')):return
        self.busy=True
        summary=self.inputs.itemById('summary')
        f=self.draft_fields()
        try:
            app=C.Application.get()
            d=m.ready(app,self.doc)
            g=self.inputs.itemById
            if self.active42 and key=='legacyArms' and g(key).value:
                g(key).value=False
                summary.text='請先勾進階原有折點走線，再切換舊分段模式。'
                return
            if self.active42 and key in ('smoothTry','turnYes','roundPath') and not self.fixed_path():
                summary.text='請使用重新預覽。'
                return
            smooth_action=bool(key and key.startswith(('smoothTail47','useTail47','cancelTail47','undoTail47','lengthen46')))
            if smooth_action:
                if not self.active42 or not self.draft or self.fixed_path() or self.seam_edit28:return
                i='AB'.index(key[-1])
                try:
                    if key.startswith(('smoothTail','lengthen46')):
                        tails42.preview_fixed(self,i,extend=key.startswith('lengthen46'))
                    elif key.startswith('cancelTail'):self.smooth47=None
                    else:
                        if key.startswith('undoTail'):
                            tails42.undo_smooth(self,i)
                        else:
                            tails42.adopt_smooth(self,i)
                        self.draft_dirty=True
                        f('draftStatus').text='順線狀態已變更，尚未存檔。'
                except ValueError as e:
                    summary.text=str(e)
                    return
            elif key not in ('redraw','spread42') and not point_picker(key):
                self.smooth47=None
            if key=='restoreVia48':
                if not self.active42 or self.fixed_path() or not self.draft:return
                tails42.restore_middle(self)
                self.draft_dirty=True
            if key and key.startswith(('addBend45','removeBend45')):
                if not self.active42 or not self.draft or self.fixed_path() or self.seam_edit28:return
                i='AB'.index(key[-1])
                try:
                    if key.startswith('add'):
                        if not tails42.add_checked(self,i):
                            self.path_update('redraw',app,d,summary)
                            return
                    else:tails42.alter(self,i,False)
                except ValueError as e:
                    summary.text=str(e)
                    return
                self.draft_dirty=True
                f('draftStatus').text='尾端彎已調整，尚未存檔。'
            if key and key.startswith(('done43','edit43')):
                if not self.active42 or not self.draft or self.fixed_path() or self.seam_edit28:return
                i='AB'.index(key[-1])
                if key.startswith('done'):
                    try:tails42.end_parts(self,i,validate=True)
                    except ValueError as e:
                        summary.text=str(e)
                        return
                tails42.tween(self,i,key.startswith('done'))
                self.draft_dirty=True
            if key and key.startswith(('world49','aim43','along60')):
                if not self.active42 or not self.draft or self.fixed_path():return
                x=g('tails42').children.itemById(key)
                i='AB'.index(key[-2]);j=int(key[-1])
                if self.done43[i] or not key.startswith(('world49','aim43','along60')[tails42.mode60(self)]) or not x.isVisible:return
                p.need(x.isValidExpression and math.isfinite(x.value),'請拖動有效長度。')
                if key.startswith('along60'):
                    if abs(10*x.value-self.draft[0][i])<1e-8:return
                    try:xyz=tails42.resize60(self,i,10*x.value)
                    except ValueError:
                        x.value=self.draft[0][i]/10
                        raise
                elif key.startswith('world49'):
                    xyz=tails42.world_to_local49(self,i,j,10*x.value)
                if not self.dragging or self.drag_key!=key:
                    self.undo42.append((i,self.offset42[i][:],self.draft[0][i],self.aim43[i][:]))
                    del self.undo42[:-32]
                self.drag_key=key if self.dragging else None
                self.focus42=key[-2]
                if key.startswith('aim43'):self.aim43[i][j]=tails42.safe_angle(x.value)
                else:
                    self.offset42[i]=xyz[:2]
                    self.draft[0][i]=xyz[2]
                self.draft_dirty=True
                self.draft_fields()('draftStatus').text='尾端已改，尚未存檔｜重新預覽後再確認。'
            elif key=='undo42' and self.undo42:
                i,xy,z,aim=self.undo42[-1]
                if self.done43[i]:
                    summary.text='請先重編 '+ 'AB'[i] +' 端，再復原該端尾端。'
                    return
                self.undo42.pop()
                self.focus42='AB'[i]
                self.offset42[i]=xy;self.draft[0][i]=z;self.aim43[i]=aim;self.draft_dirty=True
            elif key=='old42':
                if any(self.bends45):
                    g('tails42').children.itemById('old42').value=False
                    summary.text='請先撤回多段出線，再切舊折點模式。'
                    return
                self.active42=not g('tails42').children.itemById('old42').value
                self.history27.clear();self.undo42.clear()
                self.draft_dirty=True;self.preview42=None
            if key and key.startswith('local'):
                if self.swap_note is None:end_editor.action(self,key,app,d,summary)
                return
            if self.pending_end:
                if key=='redraw':end_editor.action(self,'local'+self.pending_end+('Reset' if self.restore_side else 'Try20' if getattr(self,'try20',False) else 'XYZ'),app,d,summary);return
                if key in ('acceptCuts','draftSave','draftLoad','draftQueue','draftBatch','layoutExport','replaceBoards'):
                    summary.text='端部仍在預覽，請先套用或取消。'
                    return
                end_editor.abandon(self)
            if self.local_specs and g('lockCurve').value and key in ('roundPath','freezePath','legacyArms','noJacket','layoutMode'):
                g('legacyArms').value=False
                g('endAdvanced').children.itemById('noJacket').value=False
                g('layoutMode').value='trial_cap' in self.base_path or bool(getattr(self,'trial_saved',False))
                summary.text='請先逐端恢復原路再更換骨架或模式。'
                return
            if self.local_specs and key=='lockCurve':
                g('lockCurve').value=True
                summary.text='需先恢復端部原路才能重畫主路徑。'
                return
            if key in ('draftInsert','insert43','draftDelete') and any(c.isdigit() for c in g('smoothLocks').value):
                summary.text='加刪點會改變中間點編號。請先清除順線鎖點中的數字，編輯後再指定。'
                return
            if key in ('smoothTry','smoothApply','smoothCancel') and self.swap_note is None:
                try:self.smooth_action(key,app,d,summary)
                except Exception as exc:summary.text=('靜態試畫，禁止製造。' if g('layoutMode').value else '')+'順線未套用。'+str(exc)
                return
            if self.proposal and key!='redraw':
                self.proposal=None
                self.show_proposal(False)
                self.draw(app,d,{},None,{})
            if key=='redraw' and self.proposal:
                self.draw(app,d,{},dict(path=self.proposal[2]['path'],via=[]),{})
                return
            swap=('cancelSwap','saveSwap','discardSwap')
            if key=='replaceBoards' and self.draft and (self.draft_dirty or f('draftName').value.strip()!=(self.loaded_draft or '')):
                if self.swap_note is None:self.swap_note=summary.text
                for k in swap:g(k).isVisible=True
                summary.text='有未存草稿。請選取消、儲存後換接頭或捨棄。儲存會取消同名舊排隊，捨棄會保留已存版本。'
                return
            if key in swap and self.swap_note is None:return
            if self.swap_note is not None:
                if key=='saveSwap':
                    try:self.shelf_action('draftSave',app,d)
                    except Exception as exc:
                        summary.text='儲存失敗，已保留原稿。請核對名稱和組立後重試或取消。'+str(exc)
                        return
                if key=='redraw':return
                for k in swap:g(k).isVisible=False
                summary.text,self.swap_note=self.swap_note,None
                if key=='cancelSwap':return
                if key in ('saveSwap','discardSwap'):key='replaceBoards'
            if key in ('draftRefresh','draftCompare'):
                self.shelf_action(key,app,d)
                return
            if (key in ('redraw','draftPanel','routeOptions','endAdvanced','custom') or point_picker(key)) and self.batch_entries:
                if point_picker(key) and not self.path:self.path_update(key,app,d,summary)
                return
            if key in ('preseta','presetb') and not getattr(self.inputs.itemById(key).selectedItem,'index',0):return
            if key=='layoutExport':
                import tempfile,uuid
                from pathlib import Path
                try:
                    e=self.finalize(app)
                    p.need(e.get('static_only') and not self.batch_entries,'請先完整預覽試畫。')
                    with tempfile.TemporaryDirectory() as td:
                        report,file=p.prepare(Path(td),e['request'],layout=True)
                        check_built(e['preview'],report,e.get('guide_preview'))
                        folder=Path.home()/'Documents'/'HarnessLite-Static-Only'
                        folder.mkdir(exist_ok=True,parents=True)
                        dst=folder/('STATIC-NOT-FOR-MANUFACTURE-'+uuid.uuid4().hex+'.step')
                        with dst.open('xb') as out:out.write(file.read_bytes())
                    summary.text='試畫，禁止製造。'+('水平端未驗殼體，其餘' if self.flat_choice() else '')+'露芯 R '+str(e['request']['cfg']['layout_r'])+' mm。已另存 '+str(dst)
                except Exception as exc:summary.text='試畫匯出失敗，禁止製造。'+str(exc)
                return
            if key=='draftBatch' and f('draftBatch').value:
                p.need(not g('layoutMode').value,'緊彎試畫不可批次生成。')
                p.need(not self.draft_dirty,'目前草稿有未存修改；請先存，或重新預覽後排入。')
                self.batch_entries=self.prepare_batch(d)
                f('draftStatus').text=f'待生成 {len(self.batch_entries)} 條。按「生成整條線」才開始；取消不會生成。'
                return
            self.batch_entries=None
            if key=='acceptCuts':
                rq,refs=self.path_entry(app)
                p.need(self.comparison and self.compare_stamp==(self.preview_key(rq,refs),rq['cfg']['a'],rq['cfg']['b']),'對照已變更，請重新預覽。')
                g('stripa').value,g('stripb').value=map(repr,self.comparison)
                key='stripa'
            if key in ('preseta','presetb'):
                menu=self.inputs.itemById(key)
                index=menu.selectedItem.index if menu.selectedItem else 0
                if not index:return
                key='strip'+key[-1]
                self.inputs.itemById(key).value=str((0,10,15,20)[index])
                menu.listItems.item(0).isSelected=True
            if key in ('stripa','stripb') and self.path and self.bare:
                self.bare=None;self.fixed_mode=True
            if f('draftBatch').value:f('draftBatch').value=False
            if key in ('draftRefresh','draftLoad','draftSave','draftQueue'):
                self.shelf_action(key,app,d)
                return
            if key=='quickStatic':
                on=g('quickStatic').value
                g('layoutMode').value=on
                g('kcFit').value=on
                g('fit5').value=on
                g('flatEnd').value=''
                g('layoutCap').value=''
            elif g('quickStatic').value:
                if key=='cableType' and cable_key(self.inputs)!='28-3P':
                    for knob in ('quickStatic','layoutMode','kcFit','fit5'):g(knob).value=False
                elif key in ('layoutMode','kcFit','fit5','flatEnd','layoutCap','legacyArms'):
                    g('quickStatic').value=False
            if key=='layoutMode' and not g('layoutMode').value:g('kcFit').value=False
            if key in ('kcFit','layoutMode') and not g('kcFit').value:g('fit5').value=False
            if key in ('kcFit','layoutMode') and not g('kcFit').value:g('flatEnd').value=''
            if self.draft and (waypoint_axis(key) or key in ('insertOnRoute29','quickStatic','flatEnd','smoothLocks','fit5','kcFit','layoutMode','layoutR','layoutCap','draftU','draftInsert','insert43','draftDelete','draftUndo',
                       'cableType','stripa','stripb','map_a','map_b','reverse_a','reverse_b','noJacket',
                       'shrinkZone','usableID','label','wire','od','palette','jacket','flex','min_r')):
                self.draft_dirty=True
                f('draftStatus').text=(self.loaded_draft or '目前草稿')+'｜未存修改，待重驗。更新將解除本條排隊；完整預覽後可重新排入。'
            self.verified=None
            self.select_boards(key)
            if key=='cableType':
                self.confirmed=None
                review=self.inputs.itemById('confirmTails')
                review.value=review.isEnabled=False
                self.preview_tails.clear()
            if key=='cableType':
                count=len(p.core_keys(dict(cable_type=cable_key(self.inputs))))
                for side in 'ab':
                    field=cut_fields(self.inputs)('map_'+side)
                    try:pins=p.parse_map(field.value)
                    except ValueError:pins=[]
                    if pins in (list(range(1,7)), list(range(1,11))):
                        field.value=','.join(map(str,range(1,count+1)))
            cable_controls(self.inputs,key=='cableType')
            return self.path_update(key,app,d,summary)
        except Exception as e:
            if key in ('draftRefresh','draftLoad','draftSave','draftQueue','draftBatch','draftCompare'):
                if key=='draftBatch':self.batch_entries=None;f('draftBatch').value=False
                f('draftStatus').text=str(e)
                return
            for line,_ in self.pool:
                if line.isValid:line.isVisible=False
            summary.text=diag.show('CFG01',e)
        finally:self.busy=False

class DragBoundary(getattr(C,'MouseEventHandler',object)):
    def __init__(self,stage,active):
        super().__init__()
        self.stage,self.active=stage,active
    def notify(self,args):
        self.stage.dragging=self.active
        self.stage.drag_key=None

class Change(C.InputChangedEventHandler):
    def __init__(self,stage):
        super().__init__()
        self.stage=stage
    def notify(self,args):self.stage.update(args.input.id)

class Redraw(C.CommandEventHandler):
    def __init__(self,stage):
        super().__init__()
        self.stage=stage
    def notify(self,args):
        args.isValidResult=False
        s=self.stage
        if s.group is not None and not s.group.isValid:s.update('redraw')

class Validate(C.ValidateInputsEventHandler):
    def __init__(self,session):
        super().__init__()
        self.session=session
    def notify(self,args):
        args.areInputsValid=self.session.pending_end is None and self.session.swap_note is None and not self.session.closed and self.session.can_submit()
