"""Two selection inputs. Stage imports at idle. Apply all edits in a Fusion command."""
from tempfile import TemporaryDirectory
from pathlib import Path
import math,uuid,time,json
import adsk.core as C
from . import model as m, ports as p, line_preview as preview, options, management, lead_controls, cut_guides, diagnostics as diag, staged, support47
from .ports import need

def display_version():
    try:return json.loads(Path(__file__).with_name('KCCableGeneratorFull.manifest').read_text(encoding='utf-8-sig'))['version']
    except (OSError,ValueError,KeyError,TypeError):return 'version unknown'

VERSION=display_version()
UI_PREFIX='KC_CableCommunityFull'
EVENT=UI_PREFIX+'_idle'
handlers=[]
commands={}
other_busy=lambda:False
controls=[]
overlays=set()
registered=False
job=None

def bind(event,handler):
    need(event.add(handler),'事件綁定失敗')
    handlers.append(handler)

def selected(inputs):
    out=[]
    for key in ('endA','endB'):
        field=inputs.itemById(key)
        need(field.selectionCount==1,'請分別點選 A、B 兩個外殼元件。')
        out.append(m.as_occ(field.selection(0).entity))
    return out

def board_pair(inputs):
    found=[]
    for side in 'AB':
        field=inputs.itemById('end'+side)
        if field.selectionCount!=1:
            detail=f"A 端已辨識 {p.board_name(found[0][1])}。\n" if found else ''
            raise ValueError(detail+'請點選 '+side+' 端 U 形頂面或凹槽底面。')
        with diag.phase('SEL-'+side):found.append(m.rim.locate(field.selection(0).entity))
    faces,ends=map(list,zip(*found))
    diag.require(faces[0]!=faces[1] and math.dist(ends[0]['center'],ends[1]['center'])>.01,'SEL01','兩端請選不同的板端接頭。')
    return faces,ends

def values(inputs,board_ends=None,prior=None):
    advanced=inputs.itemById('advanced').children
    def text(k):return (inputs if k=='total' else advanced).itemById(k).value.strip()
    try:cfg={k:float(text(k)) for k in ('total','a','b','bow')}
    except ValueError:raise ValueError('長度及角度請填數字，不必加單位。')
    need(all(math.isfinite(v) for v in cfg.values()),'輸入數值不正確')
    for key in ('map_a','map_b'):cfg[key]=p.parse_map(text(key))
    if board_ends:
        for side,end in zip('ab',board_ends):
            if advanced.itemById('reverse_'+side).value:
                # Resolve once to geometric holes. Rebuild consumes this canonical map unchanged.
                cfg['map_'+side]=[end['count']+1-i for i in cfg['map_'+side]]
    preview.shift(inputs,cfg)
    options.read(inputs,cfg,prior)
    cut_guides.read(inputs,cfg)
    lead_controls.read(inputs,cfg)
    if prior and prior.get('cfg',{}).get('staged') and set(cfg.get('lead_guides',{}))==set('ab'):
        cfg['staged']=True
    return cfg

def describe(inputs,ends=None,board=False,cfg=None,cut_gap=None):
    if ends is None:ends=board_pair(inputs)[1] if board else m.pair(selected(inputs))
    if cfg is None:cfg=values(inputs,ends if board else None)
    g,minimum=p.validate(cfg,ends)
    if cut_gap is not None:g=cut_gap
    a,b=ends
    msg=f"{a['part']}  →  {b['part']}\n中心距 {math.dist(a['center'],b['center']):.2f} mm，剝口直距 {g:.2f} mm\n"
    if board:
        msg=f"{p.board_name(a)} → {p.board_name(b)}，含輕量外殼\n"+msg
        msg+='實際孔位  '+ '   '.join(k.upper()+' '+','.join(map(str,cfg['map_'+k])) for k in 'ab')+'\n'
    msg+=f"總長下限 {minimum:.2f} mm，尚須滿足轉彎條件。"
    if cfg['total'] and cfg['total']<minimum-1e-7:msg+=f"\n至少短缺 {minimum-cfg['total']:.2f} mm"
    if not cfg["total"]:msg+="\n自動長度，預設分線 28 / 32 mm" if (cfg["a"],cfg["b"])==(28,32) else "\n自動長度"
    return msg

def edit_selection(inputs):
    field=inputs.itemById('editTarget')
    need(field and field.selectionCount==1,'請點選既有的線束外被或線束元件。')
    return field.selection(0).entity

def restore_inputs(inputs,rec):
    cfg=rec['cfg']
    options.restore(inputs,cfg)
    lead_controls.restore(inputs,cfg)
    cut_guides.restore(inputs,cfg)
    advanced=inputs.itemById('advanced').children
    inputs.itemById('total').value=str(cfg['total'])
    for k in ('a','b','bow'):
        advanced.itemById(k).value=str(cfg[k])
    for k in ('map_a','map_b'):
        advanced.itemById(k).value=','.join(map(str,cfg[k]))
    offsets=rec.get('free_offsets',{}) if cfg['total'] else cfg
    local=offsets.get('shoulders',[[0.,0.],[0.,0.]])
    inputs.itemById('showLocal').value=any(map(any,local))
    for key,v in zip(preview.CONTROL_KEYS,[*offsets.get('shift',[0.,0.]),*local[0],*local[1]]):
        inputs.itemById(key).value=v/10

class Change(C.InputChangedEventHandler):
    board=False
    ends=None
    main=None
    overlay=None
    editing=False
    def notify(self,args):
        if args.input.id in ('summary','help','note','legend','viaHelp','viaPick','pointXYZ','cutHelp','cutReport'):return
        inputs=self.main if self.main is not None else args.inputs
        live=self.overlay
        if live and (live.busy or live.closed):return
        if args.input.id=='acceptNumericPreview':return
        if live:
            confirm=inputs.itemById('acceptNumericPreview')
            if confirm and confirm.value:
                live.busy=True
                try:confirm.value=False
                finally:live.busy=False
        if live and args.input.id in (*options.ACTION_KEYS,*options.AXES,'via','pointIndex','restoreSaved','editTarget'):
            live.busy=True
            try:
                key=args.input.id
                if key not in options.AXES:options.hide_point(inputs,live)
                if key in options.ACTION_KEYS:options.change(inputs,key)
                if key not in ('restoreSaved','editTarget'):options.move_point(inputs,live,key)
            except Exception as err:
                options.hide_point(inputs,live)
                live.clear()
                inputs.itemById('summary').text=diag.show('CFG01',err)
                return
            finally:live.busy=False
        if live and args.input.id in ('resetOffsets','restoreSaved'):
            live.busy=True
            try:
                if args.input.id=='resetOffsets':
                    for k in preview.CONTROL_KEYS:inputs.itemById(k).value=0.
                elif live.target:
                    restore_inputs(inputs,live.target['rec'])
            finally:live.busy=False
        if args.input.id in ('endA','endB','editTarget'):
            self.ends=None
            if self.editing:self.overlay.target=None
            if live:live.controls()
        if live and args.input.id in ('leadEnableda','leadEnabledb'):
            live.busy=True
            try:lead_controls.seed(inputs,args.input.id[-1],self.ends,live.target['rec'] if self.editing and live.target else None,live.lead_seeded)
            finally:live.busy=False
        if live and args.input.id=='shortJump':
            live.busy=True
            try:
                ends=self.ends or (board_pair(inputs)[1] if self.board else m.pair(selected(inputs)))
                p.need(float(inputs.itemById('total').value)==0,'使用短跳線預設前，總長請設為 0。')
                cfg=dict(lead_guides=cut_guides.short_preset(ends))
                cut_guides.restore(inputs,cfg)
                legacy=lead_controls.fields(inputs)
                for k in 'ab':legacy('leadEnabled'+k).value=False
            except Exception as e:
                inputs.itemById('summary').text=diag.show('CFG01',e)
                return
            finally:live.busy=False
        if live and args.input.id in ('cutOna','cutOnb','leadEnableda','leadEnabledb'):
            cut,legacy=cut_guides.fields(inputs),lead_controls.fields(inputs)
            k=args.input.id[-1]
            live.busy=True
            try:
                if args.input.id.startswith('cut') and cut('cutOn'+k).value:legacy('leadEnabled'+k).value=False
                elif args.input.id.startswith('lead') and legacy('leadEnabled'+k).value:cut('cutOn'+k).value=False
            finally:live.busy=False
        self.refresh(inputs)

    def refresh(self,inputs):
        live=self.overlay
        if live and (live.closed or live.busy):return
        if live:live.busy=True
        try:
            try:
                # Only cache display information. plan() re-reads both endpoints.
                if self.editing and self.ends is None:
                    design=m.ready(C.Application.get(),live.doc)
                    target=m.edit_target(design,edit_selection(inputs))
                    restore_inputs(inputs,target['rec'])
                    live.target=target
                    self.ends=target['ends']
                elif self.ends is None:self.ends=board_pair(inputs)[1] if self.board else m.pair(selected(inputs))
                if live:
                    show=inputs.itemById('showLocal').value
                    for key in preview.CONTROL_KEYS[2:]:
                        field=inputs.itemById(key)
                        if field.isVisible!=show:field.isVisible=show
                    try:fixed=bool(float(inputs.itemById('total').value))
                    except ValueError:fixed=True
                    if fixed:live.controls()
                    for key in ('showLocal','resetOffsets'):
                        field=inputs.itemById(key)
                        if field.isEnabled!=(not fixed):field.isEnabled=not fixed
                if live:
                    lead_controls.controls(inputs,C,self.ends,live.lead_handles)
                    cut_guides.controls(inputs,C,self.ends,live.lead_handles)
                prior=live.target['rec'] if self.editing else None
                with diag.phase('CFG01'):cfg=values(inputs,self.ends if self.board else None,prior)
                if live:
                    app=C.Application.get()
                    d=m.ready(app,live.doc)
                    with diag.phase('CFG01'):p.validate(cfg,self.ends)
                    with diag.phase('RTE01'):data=live.show(app,d.rootComponent,p.route_request(self.ends,cfg,prior))
                    msg=describe(inputs,self.ends,self.board,cfg,math.dist(data['path'][0],data['path'][-1]))
                    radius=data['radius']
                    radius_text='直線' if radius is None else f"{data['zone']}最小 R 約 {radius:.1f} mm"
                    if radius is not None and radius<41:radius_text+='，低於暫定 41 mm'
                    mode='定長，偏移停用，請調彎向角' if cfg['total'] else '自動，拖曳箭頭或輸入偏移'
                    if fixed and prior and (prior.get('free_offsets') or 'shift' in prior['cfg'] or 'shoulders' in prior['cfg']):
                        mode='定長，保留上次已套用偏移，總長改 0 可恢復'
                    if cfg.get('shoulders') and not show:mode+='（前後段偏移仍生效）'
                    if p.guided(cfg):
                        mode=f"必經 {len(data['via'])} 點，避障 {len(cfg.get('boxes',[]))} 件，繞行 {len(data['detours'])} 點"
                        if cfg.get('shortest') or cfg.get('lead_turns'):
                            mode+=f"。分線轉角 {data['angles'][0]:g}° / {data['angles'][1]:g}°"
                        if cfg.get('lead_turns') and not cfg.get('boxes'):mode+='。未選障礙物，未檢查板件干涉。'
                    total=f"預覽總軸長 {data['total']:.2f} mm"
                    if cfg.get('shortest'):total=f"候選最短 {data['total']:.2f} mm"
                    if prior and 'actual_total_mm' in prior:
                        diff=data['total']-prior['actual_total_mm']
                        total+=f"（較原線束 {diff:+.2f} mm）" if abs(diff)>=.005 else '（長度未變）'
                    elif 'straight_lead_total' in data:
                        total+=f"（較直出分線 {data['total']-data['straight_lead_total']:+.2f} mm）"
                    msg=msg.split('總長下限')[0]+total+'\n'+radius_text+'\n'+mode
                    cut_guides.show(inputs,data,cfg.get('flex',6))
                    if live.graphics_error:
                        if not self.board:
                            msg+='\nA 孔位 '+','.join(map(str,cfg['map_a']))+'；B 孔位 '+','.join(map(str,cfg['map_b']))
                        msg+='\n路徑已算出，畫面無法顯示：' +live.graphics_error+'。核對數值後才勾選繼續。'
                else:msg=describe(inputs,self.ends,self.board,cfg)
            except Exception as e:
                if live:
                    live.clear()
                    cut_guides.show(inputs)
                    if self.ends is None:
                        live.controls()
                        lead_controls.controls(inputs,C,None,live.lead_handles)
                        cut_guides.controls(inputs,C,None,live.lead_handles)
                msg=str(e)
            inputs.itemById('summary').text=msg
        finally:
            if live:live.busy=False

class Redraw(C.CommandEventHandler):
    def __init__(self,change):
        super().__init__()
        self.change=change
    def notify(self,args):
        args.isValidResult=False
        live=self.change.overlay
        if not live.visible() and not live.graphics_error:
            self.change.refresh(self.change.main)

class Destroy(C.CommandEventHandler):
    def __init__(self,live):
        super().__init__()
        self.live=live
    def notify(self,args):
        overlays.discard(self.live)
        self.live.close()

def form(inputs,board=False,interactive=False,editing=False):
    if editing:
        sel=inputs.addSelectionInput('editTarget','既有線束','選取輕量線束元件或其外被')
        sel.isUseCurrentSelections=False
        need(sel.addSelectionFilter('SolidBodies') and sel.addSelectionFilter('Occurrences') and
             sel.setSelectionLimits(1,1),'無法建立線束選取欄位')
        inputs.addTextBoxCommandInput('note','','原線束保留供比對。孔位顯示已換算的幾何孔號。取消不改動原件。',2,True)
        inputs.addBoolValueInput('restoreSaved','還原原線束設定',False,'',False)
    if board:
        note=inputs.addTextBoxCommandInput('note','','直立板座點 U 形頂面或槽底；Generic-6P-side 直角座點插口正面長邊。<br>俯視、U 形長邊在上時，孔號由右往左。<br>請核對電氣 PIN 1，需要時展開下方設定反轉。',3,True)
        if note:note.isFullWidth=True
    for key,side in ([] if editing else [('endA','A'),('endB','B')]):
        if board:
            s=inputs.addSelectionInput(key,side+' 端板座',m.rim.HELP)
            s.isUseCurrentSelections=False
            need(s.addSelectionFilter('PlanarFaces'),'無法設定平面選取')
        else:
            s=inputs.addSelectionInput(key,side+' 端接頭','點選 '+side+' 端 Generic 接頭外殼或瀏覽器元件')
            need(s.addSelectionFilter('SolidBodies') and s.addSelectionFilter('Occurrences'),'無法建立選取欄位')
        need(s.setSelectionLimits(1,1),'無法設定選取數量')
    summary=inputs.addTextBoxCommandInput('summary','量測',m.rim.HELP if board else '請分別點選 A、B 端的外殼元件。',8 if board else 6,True)
    if editing and summary:summary.text='請選擇既有輕量線束。'
    inputs.addStringValueInput('total','總長 mm（0 自動）','0')
    if interactive:
        confirm=inputs.addBoolValueInput('acceptNumericPreview','已核對長度和孔位，不看藍線生成',True,'',False)
        confirm.isVisible=False
        cut_guides.form(inputs,C)
        cut_guides.controls(inputs,C,None,{})
        cut_guides.show(inputs)
        lead_controls.form(inputs,C)
        lead_controls.controls(inputs,C,None,{})
        options.form(inputs,editing)
        preview.add_controls(inputs,C)
        legend=inputs.addTextBoxCommandInput('legend','','藍線為主段，橘線為兩端分線方向。'+('按「套用修改」才更新原線束。' if editing else '按「生成線束」才建立實體。'),2,True)
        if legend:legend.isFullWidth=True
    group=inputs.addGroupCommandInput('advanced','分線、腳位及定長彎向')
    group.isExpanded=False
    advanced=group.children
    helpbox=advanced.addTextBoxCommandInput('help','六芯','總長含兩端分線，填 0 隨姿態重算。<br>腳位依六個色碼順序，預設黑、白、紅、綠、黃、棕。',3,True)
    if summary:summary.isFullWidth=True
    if helpbox:helpbox.isFullWidth=True
    for key,label,initial in [('a','A 端分線 mm','28'),
            ('b','B 端分線 mm','32'),('bow','定長彎向 °','0'),('map_a','A 腳位','1,2,3,4,5,6'),('map_b','B 腳位','1,2,3,4,5,6')]:
        advanced.addStringValueInput(key,label,initial)
    if board:
        for side in 'ab':
            advanced.addBoolValueInput('reverse_'+side,side.upper()+' 端反轉孔號',True,'',False)

def busy():
    global job
    if job and job['phase'] in ('queued','ready') and time.monotonic()-job['queued_at']>30:
        job=None
    return job is not None

def plan(app,action,inputs,overlay=None):
    global job
    need(not other_busy(),"請等待接頭插入完成")
    need(registered and not busy(),'上一個線束作業還沒結束')
    doc=app.activeDocument
    d=m.ready(app,doc)
    if action=='edit':
        need(overlay and overlay.target,'請先選擇既有線束並確認預覽。')
        entry=m.edited(d,edit_selection(inputs),overlay.target,values(inputs,prior=overlay.target['rec']))
        if entry is None:
            app.userInterface.statusMessage='線束設定和位置未改變，已保留原件。'
            return
        entry['preview']=overlay.approve(entry['request'])
        if entry['request']['cfg'].get('lead_guides'):
            entry['guide_preview']=overlay.last[1]['guide_details']
        overlay.clear()
        entries=[entry]
    elif action=='staged':
        need(overlay.can_submit(),"請進入③，核對兩端剝長及完整檢查。")
        entries=(overlay.prepare_batch(d) if overlay.batch_entries else [overlay.finalize(app)])
    elif action in ('create','board'):
        if action=='board':
            items,ends=board_pair(inputs)
            entries=[m.record(items,ends,values(inputs,ends))]
        else:
            items=selected(inputs)
            entries=[m.record(items,m.pair(items),values(inputs))]
        if overlay:
            entries[0]['preview']=overlay.approve(entries[0]['request'])
            if entries[0]['request']['cfg'].get('lead_guides'):
                entries[0]['guide_preview']=overlay.last[1]['guide_details']
            overlay.clear()
    else:
        pick=inputs.itemById('rebuildTarget')
        need(pick and pick.selectionCount==1,'請指定一條輕量線束。')
        target=pick.selection(0).entity
        need(target in d.rootComponent.occurrences and m.attr(target,'cable'),'請選根元件內的一條輕量線束。')
        targets=[target]
        need(targets,'根元件找不到輕量線束。請使用「建立輕量線束」，本版不改寫舊版實體。')
        entries=[e for e in (m.linked(d,o) for o in targets) if e is not None]
        if not entries:
            app.userInterface.statusMessage='接頭和線束位置未改變，無需重建。'
            return
    for item in entries:
        if 'layout_r' in item['request']['cfg']:
            need(action=='staged' and len(entries)==1 and item.get('static_only') and not item.get('old') and not item.get('draft_name'),'靜態試畫不可正式或批次生成。')
    enqueue(d,doc,entries)

def enqueue(d,doc,entries):
    global job
    app=C.Application.get()
    need(registered and not busy() and not other_busy(),'上一個線束作業還沒結束')
    job=dict(doc=doc,entries=entries,token=uuid.uuid4().hex,phase='queued',
             before=(d.timeline.count,d.rootComponent.occurrences.count))
    # Fusion 2707.1.23 can return false while dispatching this event from the UI thread.
    job['queued_at']=time.monotonic()
    try:app.fireCustomEvent(EVENT,job['token'])
    except Exception:
        job=None
        raise

def current(app,j):
    d=m.ready(app,j['doc'])
    need((d.timeline.count,d.rootComponent.occurrences.count)==j['before'],'組立已變更，請重新執行')
    from . import portable_route
    for e in j['entries']:
        if 'portable_raw' in e:portable_route.checked(d,e)
        else:m.check(d,e)
    return d

class Idle(C.CustomEventHandler):
    def notify(self,args):
        global job
        j=job
        if not (registered and j and args.additionalInfo==j['token'] and j['phase']=='queued'):return
        app=C.Application.get()
        ui=app.userInterface
        failed_entry=None
        try:
            need(ui.activeCommand in ('','SelectCommand',None),'請結束其他命令後再試')
            j['phase']='staging'
            need(time.monotonic()-j['queued_at']<=30,'排程逾時，請重新執行')
            with diag.phase('REF01'):current(app,j)
            for i,e in enumerate(j['entries'],1):
                failed_entry=e
                if e.get('style_only'):continue
                ui.statusMessage=f"線束 {i}/{len(j['entries'])}，計算及回讀 STEP…"
                with TemporaryDirectory(prefix='KC_CBLite_') as tmp:
                    with diag.phase('STP01'):
                        if e.get('static_only'):r,path=p.prepare(Path(tmp),e['request'],layout=True)
                        else:r,path=p.prepare(Path(tmp),e['request'])
                    need(registered and job is j,'已取消')
                    if 'preview' in e:
                        with diag.phase('STP02'):preview.check_built(e['preview'],r,e.get('guide_preview'))
                    with diag.phase('IMP01'):e['solids']=m.stage(app,j['doc'],path,r,None if 'portable_raw' in e else m.changed_roles(e))
                    e['report']=r
            need(registered and job is j,'已取消')
            with diag.phase('REF01'):current(app,j)
            j['phase']='ready'
            j['queued_at']=time.monotonic()
            need(commands['apply'].execute(),'啟動線束套用命令失敗')
        except Exception as e:
            if not registered or job is not j:
                ui.statusMessage='線束已取消'
                ui.messageBox('已取消',f'HarnessLite {VERSION}')
                return
            support47.remember_issue(j['doc'],diag.show('JOB01',e),failed_entry)
            job=None
            ui.statusMessage='線束未完成'
            ui.messageBox(diag.show('JOB01',e),f'HarnessLite {VERSION}')

def commit(app):
    global job
    j=job
    need(registered and j and j['phase']=='ready','無待套用線束')
    j['phase']='applying'
    try:
        need(time.monotonic()-j['queued_at']<=30,'套用線束逾時，請重新執行')
        with diag.phase('REF01'):d=current(app,j)
        summaries=[]
        from . import portable_route
        for e in j['entries']:
            if 'portable_raw' in e:
                with diag.phase('APP01'):portable_route.apply(d,e)
                summaries.append('原走線已更新；如有裁線長，請重新確認後出圖。')
                continue
            with diag.phase('APP01'):e['applied']=m.apply(d,e)
            e.pop('solids',None)
            e.pop('oem_solid',None)
            if e.get('style_only'):
                summaries.append('已更新名稱或線色，保留原幾何')
                continue
            r=e['report']
            radius=r['radius']
            msg=f"總軸長 {r['total']:.2f} mm，外被 {r['main']:.2f} mm"
            if radius is not None:
                msg+=f"。取樣最小半徑 {radius:.2f} mm"
                if radius<61.5:msg+='，低於移動預覽值 61.5 mm'
                if radius<41:msg+='，低於靜態預覽值 41 mm'
            rec=json.loads(m.attr(e['applied'],'cable'))
            if any(p.board_port(end) for end in e['request']['ends']):msg+='；此規格仍為示意外殼'
            summaries.append(('緊彎試畫，禁止製造。' if e.get('static_only') else '')+msg)
        for e in j['entries']:
            if 'portable_raw' in e:continue
            with diag.phase('APP02'):
                m.check_sources(d,e)
                refs=m.cable(d,e['applied'])
                need(e['refs'] is None or refs==e['refs'],'套用後線束參照已改變，要求中止交易')
        note=''
        if j['entries'] and 'draft_name' in j['entries'][0]:
            from . import draft_book
            try:draft_book.consume(j['doc'],j['entries'])
            except Exception:note='（線束已生成，草稿待生成標記未清除）'
        support47.forget_issue(j['doc'])
        app.userInterface.statusMessage='線束完成。'+' / '.join(summaries)+note
    finally:job=None

class Execute(C.CommandEventHandler):
    def __init__(self,action,doc,overlay=None):
        super().__init__()
        self.action=action
        self.doc=doc
        self.overlay=overlay
        self.token=job['token'] if action=='apply' and job and job['phase']=='ready' else None
    def notify(self,args):
        global job
        try:
            app=C.Application.get()
            diag.require(self.doc==app.activeDocument,'REF01','目標文件已切換')
            if self.action=='manager':return
            elif self.action=='apply':
                need(job and self.token==job['token'],'線束作業已過期，未套用。')
                commit(app)
            else:plan(app,self.action,args.command.commandInputs,self.overlay)
        except Exception as exc:
            if self.action in ('staged','apply'):support47.remember_issue(self.doc,diag.show('JOB01',exc))
            if self.action=='apply' and job and self.token==job['token']:job=None
            args.executeFailed=True
            args.executeFailedMessage=diag.show('JOB01' if self.action in ('apply','manager') else 'CFG01',exc)

class Created(C.CommandCreatedEventHandler):
    def __init__(self,action):
        super().__init__()
        self.action=action
        self.live=[]
    def notify(self,args):
        app=C.Application.get()
        cmd=args.command
        self.live.clear()
        overlay=None
        try:
            if self.action=='staged':
                m.ready(app,app.activeDocument)
                preview.python_executable()
                cmd.isExecutedWhenPreEmpted=False
                cmd.okButtonText='生成整條線'
                cmd.setDialogInitialSize(505,650)
                route_fields=staged.form(cmd.commandInputs)
                overlay=staged.Session(app.activeDocument,route_fields)
                overlays.add(overlay)
                for name,active in [('mouseDragBegin',True),('mouseDragEnd',False)]:
                    event=getattr(cmd,name,None)
                    if event is not None:
                        hook=staged.DragBoundary(overlay,active)
                        self.live.append(hook)
                        need(event.add(hook),'草稿拖動事件綁定失敗')
                for event,hook in [(cmd.destroy,Destroy(overlay)),(cmd.inputChanged,staged.Change(overlay)),
                                   (cmd.executePreview,staged.Redraw(overlay)),(cmd.validateInputs,staged.Validate(overlay))]:
                    self.live.append(hook)
                    need(event.add(hook),'分段預覽事件綁定失敗')
            elif self.action in ('create','board','edit'):
                m.ready(app,app.activeDocument)
                preview.python_executable()
                board=self.action=='board'
                editing=self.action=='edit'
                cmd.isExecutedWhenPreEmpted=False
                cmd.okButtonText='套用修改' if editing else '生成線束'
                cmd.setDialogInitialSize(485,575 if board or editing else 495)
                form(cmd.commandInputs,board,True,editing)
                overlay=preview.Live(C,m.F,app.activeDocument,cmd.commandInputs)
                overlays.add(overlay)
                change=Change()
                change.editing=editing
                change.board,change.main,change.overlay=board,cmd.commandInputs,overlay
                for event,hook in [(cmd.destroy,Destroy(overlay)),(cmd.inputChanged,change),(cmd.executePreview,Redraw(change))]:
                    self.live.append(hook)
                    need(event.add(hook),'中心線預覽事件綁定失敗')
                if editing:management.bind_target(app,cmd,self.live,C)
            elif self.action=='rebuild':
                pick=cmd.commandInputs.addSelectionInput('rebuildTarget','只重建這條','選取根層線束元件')
                pick.isUseCurrentSelections=False
                pick.addSelectionFilter('Occurrences')
                pick.setSelectionLimits(1,1)
                cmd.isExecutedWhenPreEmpted=False
                cmd.okButtonText='重建所選線束'
            elif self.action=='portable':
                from . import portable_route
                portable_route.native(app,cmd,self.live,enqueue)
                return
            elif self.action=='manager':
                management.native(app,cmd,self.live,C)
            else:cmd.isAutoExecute=True
            self.live.append(Execute(self.action,app.activeDocument,overlay))
            need(cmd.execute.add(self.live[-1]),'執行事件失敗')
        except Exception as exc:
            if overlay:
                overlays.discard(overlay)
                overlay.close()
            cmd.isAutoExecute=False
            app.userInterface.messageBox(diag.show('JOB01',exc),f'HarnessLite {VERSION}')

def run(context):
    global registered
    if registered:return
    app=C.Application.get()
    ui=app.userInterface
    try:
        panel=ui.allToolbarPanels.itemById('SolidModifyPanel')
        need(panel,'找不到實體的修改面板')
        event=app.registerCustomEvent(EVENT)
        need(event,'無法註冊事件')
        registered=True
        bind(event,Idle())
        for action,title,helptext in [('staged',f'線束走線 [{VERSION}]','選接頭、定出線與路徑、順線及生成'),('board',f'從板端建立線束 [{VERSION}]','點選兩個支援的直立板座頂面或槽底，建立輕量外殼及六芯線束'),
                ('create','建立輕量線束','選取兩個 Generic 外殼，建立 3P-28AWG 線束'),
                ('edit','編輯輕量線束','預覽並修改既有線束的長度、走線及幾何孔位'),
                ('portable','編輯原走線','打開獨立線束檔，偏移中段並更新同一條線'),
                ('manager','線束管理','列出根組立線束、尺寸與腳位，選取或編輯'),
                ('rebuild','重建輕量線束','只重建選取的輕量線束'),('apply','套用線束幾何','內部命令')]:
            cid=UI_PREFIX+'_'+action
            need(ui.commandDefinitions.itemById(cid) is None,'命令已存在')
            cmd=ui.commandDefinitions.addButtonDefinition(cid,title,helptext)
            need(cmd,'無法建立命令')
            commands[action]=cmd
            bind(cmd.commandCreated,Created(action))
            if action in ('staged','manager','portable'):
                ctrl=panel.controls.addCommand(cmd)
                need(ctrl,'工具列建立失敗')
                controls.append(ctrl)
    except Exception as exc:
        stop(context)
        ui.messageBox(diag.show('LOAD01',exc),f'HarnessLite {VERSION} 載入失敗')

def stop(context):
    global registered,job
    job=None
    management.stop()
    for overlay in list(overlays):
        try:overlay.close()
        except Exception:pass
        finally:overlays.discard(overlay)
    if registered:C.Application.get().unregisterCustomEvent(EVENT)
    registered=False
    for item in list(reversed(controls))+list(commands.values()):
        if item and item.isValid:item.deleteMe()
    controls.clear();commands.clear();handlers.clear()
