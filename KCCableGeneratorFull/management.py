"""Read lightweight metadata on demand. Resolve only the row explicitly requested."""
import json,uuid,time,hashlib
from . import model as m, ports as p
from .ports import need
from . import scheme

ID='KC_CableCommunityFull_list38'
palette=None
document=None
scope=None
tokens={}
pending=None
hook=None

def row(name,rec):
    cfg=rec['cfg']
    return dict(name=scheme.label(name,rec),item_en=(rec.get('wiring') or {}).get('wName',''),parts=rec['parts'],length=rec.get('actual_total_mm'),
                mode='比較方案' if rec.get('comparison') else '定長' if cfg['total'] else '最短搜尋' if cfg.get('shortest') else '自動',
                od=cfg.get('od',4.1),wire=cfg.get('wire',.7),
                colors=[m.color(cfg,'A.'+k) for k in p.core_keys(cfg)],jacket=m.color(cfg,'Jacket'),
                pins=list(zip(cfg['map_a'],cfg['map_b'])),via=cfg.get('via',[]),
                obstacles=len(cfg.get('boxes',[])),boxes=cfg.get('boxes',[]),
                leadDimensions=rec.get('lead_dimensions',[]),
                leads=rec.get('leads',[]),angles=rec.get('angles',[]),path=rec.get('overview',[]))

def listing(app,previous=None):
    global document,tokens,scope
    same=document is not None and document==app.activeDocument
    if not same:scope=uuid.uuid4().hex
    old=tokens.get(previous) if same else None
    selected=None
    document=None
    tokens={}
    d=m.ready(app,app.activeDocument)
    prior=None
    if old:
        try:prior=m.unique(d,old[0])
        except Exception:pass
    result=[]
    for occ in d.rootComponent.occurrences:
        raw=m.attr(occ,'cable')
        if not raw:continue
        key=uuid.uuid4().hex
        try:
            data=row(occ.component.name,json.loads(raw))
            if prior is not None and occ==prior:selected=key
            tokens[key]=(occ.entityToken,hashlib.sha256(raw.encode()).digest())
        except (TypeError,ValueError,KeyError,IndexError):
            data=dict(name=occ.component.name,error='資料不完整')
        result.append(dict(data,key=key,identity=hashlib.sha256((scope+occ.entityToken).encode()).hexdigest(),visible=bool(occ.isLightBulbOn)))
    document=app.activeDocument
    return dict(document=document.name,items=result,scope=scope,selected=selected,changed=not same)

def action(app,kind,key,cb):
    global pending
    need(cb.registered and not cb.busy() and not cb.other_busy(),'請先完成目前作業。')
    if kind=='list':return listing(app,key)
    d=m.ready(app,document)
    need(kind in ('select','edit','toggle') and key in tokens,'請重新整理清單。')
    token,digest=tokens[key]
    occ=m.unique(d,token)
    raw=m.attr(occ,'cable')
    need(occ in d.rootComponent.occurrences and hashlib.sha256(raw.encode()).digest()==digest,'線束已改變，請重新整理。')
    ui=app.userInterface
    need(ui.activeCommand in ('','SelectCommand',None),'請先結束其他命令。')
    if kind=='toggle':
        occ.isLightBulbOn=not occ.isLightBulbOn
    elif kind=='select':
        ui.activeSelections.clear()
        need(ui.activeSelections.add(occ),'無法選取，請先顯示線束。')
    else:
        pending=(document,token,raw,time.monotonic())
        try:need(cb.commands['edit'].execute(),'無法啟動編輯。')
        except Exception:
            pending=None
            raise
    return dict(ok=True)

def bind_target(app,cmd,handlers,C):
    global pending
    if not pending:return
    doc,token,raw,at=pending
    pending=None
    if doc!=app.activeDocument or time.monotonic()-at>5:return
    class Populate(C.CommandEventHandler):
        done=False
        def notify(self,args):
            if self.done:return
            self.done=True
            try:
                occ=m.unique(m.ready(app,doc),token)
                need(m.attr(occ,'cable')==raw,'已變動，請重選。')
                need(cmd.commandInputs.itemById('editTarget').addSelection(occ),'請手動選取線束。')
            except Exception as e:cmd.commandInputs.itemById('summary').text=str(e)
    h=Populate()
    handlers.append(h)
    need(cmd.activate.add(h),'無法連結選取事件。')

def native(app,cmd,live,C):
    # Use only native fields; this command never opens the HTML palette.
    cmd.isExecutedWhenPreEmpted=False
    cmd.setDialogInitialSize(520,350)
    cmd.okButtonText='關閉'
    doc=app.activeDocument
    inputs=cmd.commandInputs
    pick=inputs.addDropDownCommandInput('hlRow','已生成線束',C.DropDownStyles.TextListDropDownStyle)
    status=inputs.addStringValueInput('hlStatus','狀態','')
    info=inputs.addStringValueInput('hlInfo','線材／長度','')
    pins1=inputs.addStringValueInput('hlPins1','A → B 腳位','')
    pins2=inputs.addStringValueInput('hlPins2','其餘腳位','')
    for field in (status,info,pins1,pins2):field.isReadOnly=True
    toggle=inputs.addBoolValueInput('hlToggle','切換顯示／隱藏',False,'',False)
    locate=inputs.addBoolValueInput('hlLocate','在組立中選取',False,'',False)
    inputs.addBoolValueInput('hlRefresh','重新整理',False,'',False)
    entries=[]
    def current():
        need(app.activeDocument==doc,'已切換文件，請重開線束管理。')
        i=pick.selectedItem.index if pick.selectedItem else -1
        need(0<=i<len(entries),'先從清單選一條線束。')
        token,label=entries[i]
        design=m.ready(app,doc)
        occ=m.unique(design,token)
        raw=m.attr(occ,'cable')
        need(occ in design.rootComponent.occurrences and raw,'此線束已移除，請重新整理。')
        return occ,raw,label
    def fields():
        toggle.isEnabled=locate.isEnabled=False
        info.value=pins1.value=pins2.value=''
        if not entries:
            status.value='此組立沒有已生成線束。'
            return
        occ,raw,label=current()
        on=bool(occ.isLightBulbOn)
        status.value=f'{len(entries)} 條｜{label}｜'+('顯示中' if on else '已隱藏')
        toggle.isEnabled=True
        locate.isEnabled=on
        try:
            r=row(occ.component.name,json.loads(raw))
            total=r['length']
            size='未記錄' if total is None else f'{total:.2f} mm'
            info.value=(r['item_en'] or 'TBD')+'｜'+' → '.join(r['parts'])+f"｜{size}｜外被 Ø{r['od']:g}"
            pairs=[f'{a}→{b}' for a,b in r['pins']]
            pins1.value='  '.join(pairs[:5])
            pins2.value='  '.join(pairs[5:])
        except (TypeError,ValueError,KeyError,IndexError):
            info.value='尚無完整長度或腳位資料；仍可顯示／隱藏。'
    def refresh():
        keep=entries[pick.selectedItem.index][0] if pick.selectedItem and pick.selectedItem.index<len(entries) else None
        need(app.activeDocument==doc,'已切換文件，請重開線束管理。')
        next_rows=[]
        for occ in m.ready(app,doc).rootComponent.occurrences:
            raw=m.attr(occ,'cable')
            if not raw:continue
            try:label=scheme.label(occ.component.name,json.loads(raw))
            except (ValueError,TypeError,AttributeError):label=occ.component.name
            next_rows.append((occ.entityToken,label))
        entries[:]=next_rows
        pick.listItems.clear()
        idx=next((i for i,(t,_) in enumerate(entries) if t==keep),0)
        for i,(_,name) in enumerate(entries):pick.listItems.add(f'{i+1}. {name}',i==idx,'')
        pick.isEnabled=bool(entries)
        fields()
    class Change(C.InputChangedEventHandler):
        busy=False
        def notify(self,args):
            key=args.input.id
            if self.busy or key not in ('hlRow','hlToggle','hlLocate','hlRefresh'):return
            self.busy=True
            try:
                if key=='hlRefresh':refresh()
                elif key=='hlRow':fields()
                else:
                    occ,_,_=current()
                    if key=='hlToggle':
                        occ.isLightBulbOn=not occ.isLightBulbOn
                        fields()
                    else:
                        need(occ.isLightBulbOn,'請先顯示這條線束。')
                        selection=app.userInterface.activeSelections
                        selection.clear()
                        need(selection.add(occ),'無法選取這條線束。')
            except Exception as exc:status.value=str(exc)[:140]
            finally:self.busy=False
    try:refresh()
    except Exception as exc:status.value=str(exc)[:140]
    hook=Change()
    live.append(hook)
    need(cmd.inputChanged.add(hook),'線束清單無法綁定操作，請重開。')

def show(app,cb,C):
    global palette,hook
    if palette and palette.isValid:
        palette.isVisible=True
        palette.sendInfoToHTML('refresh','{}')
        return
    class Messages(C.HTMLEventHandler):
        def notify(self,args):
            try:
                need(len(args.data)<256,'要求過長。')
                result=action(app,args.action,json.loads(args.data).get('key'),cb)
            except Exception as e:result=dict(error=str(e))
            args.returnData=json.dumps(result,ensure_ascii=False)
    palette=app.userInterface.palettes.add2(ID,'線束管理',(p.HOME/'manager.html').as_uri(),False,True,True,940,680)
    need(palette,'無法建立線束管理面板。')
    hook=Messages()
    need(palette.incomingFromHTML.add(hook),'無法連結線束管理面板。')
    palette.isVisible=True
    try:palette.setSize(940,680)
    except Exception:pass

def stop():
    global palette,hook,document,pending
    if palette and palette.isValid:palette.deleteMe()
    palette=hook=document=pending=None
    tokens.clear()
