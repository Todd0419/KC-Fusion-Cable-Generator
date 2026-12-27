"""Command-owned drawing and a bounded pipe to the local centerline calculator."""
import json, math, os, queue, subprocess, threading, tempfile
from pathlib import Path
from . import ports as p, diagnostics as diag
from .route_issue import RouteIssue

def read_reply(stream,box):
    # No Fusion API calls off the main thread.
    try:
        for line in stream:
            box.put(line)
    finally:box.put(None)

def verify_line(req,data):
    def vectors(points,n):
        return isinstance(points,list) and len(points)==n and all(
            isinstance(q,list) and len(q)==3 and
            all(type(v) in (int,float) and math.isfinite(v) for v in q) for q in points)
    msg='中心線回傳資料異常，請重新預覽。'
    p.need(isinstance(data,dict) and vectors(data.get('path'),129) and
           vectors(data.get('directions'),2) and vectors(data.get('origins'),2),msg)
    local=data.get('shoulder_origins')
    p.need(isinstance(local,list) and len(local)==2 and all(vectors(pair,2) for pair in local),msg)
    cfg=req['cfg']
    for e,key,index in zip(req['ends'],'ab',(0,-1)):
        cut=p.add(e['center'],e['exit'],cfg[key])
        if p.guided(cfg):
            lead=data['leads'][0 if key=='a' else 1]
            p.need(vectors(lead,len(lead)) and len(lead)>=2 and math.dist(lead[0],e['center'])<1e-5,msg)
            cut=lead[-1]
        p.need(math.dist(cut,data['path'][index])<1e-5,msg)
    lead_sum=cfg['a']+cfg['b']
    if cfg.get('lead_guides'):
        details=data.get('guide_details')
        p.need(isinstance(details,list) and len(details)==2,msg)
        lead_sum=0
        for k,d,index in zip('ab',details,(0,-1)):
            p.need(type(d.get('length')) in (float,int) and 0<d['length']<=100 and
                   vectors([d.get('cut')],1) and math.dist(d['cut'],data['path'][index])<1e-5,msg)
            guide=cfg['lead_guides'].get(k)
            if guide:
                end=req['ends'][0 if k=='a' else 1]
                cut=end['center']
                for value,axis in zip(guide['cut'],(end['row'],end['exit'],p.cross(end['row'],end['exit']))):
                    cut=p.add(cut,axis,value)
                p.need(math.dist(cut,d['cut'])<1e-5,msg)
            lead_sum+=d['length']
            p.need([c['pin'] for c in d['cores']]==cfg['map_'+k] and
                   all(vectors(c['path'],49) and type(c['length']) in (float,int) and 0<c['length']<150
                       and (c['radius'] is None or (type(c['radius']) in (float,int) and
                                                    math.isfinite(c['radius']) and c['radius']>0))
                       for c in d['cores']),msg)
    total,radius=data.get('total'),data.get('radius')
    p.need('zone' in data and (data['zone'] is None if radius is None else data['zone'] in ('前段','中段','後段')) and
           type(total) in (float,int) and math.isfinite(total) and total>lead_sum and
           (not cfg['total'] or abs(total-cfg['total'])<1e-5) and 'radius' in data and
           (radius is None or (type(radius) in (int,float) and math.isfinite(radius) and radius>=10)),msg)

def python_executable():
    exe=p.runtime_python()
    diag.require(exe.is_file(),'ENV01','找不到本版專用環境。請勿單獨搬移 HarnessLite。')
    return exe

class Calculator:
    def __init__(self):
        self.proc=None
        self.cache={}
        self.stderr=None

    def start(self):
        exe=python_executable()
        env={k:v for k,v in os.environ.items() if not k.upper().startswith('PYTHON')}
        self.box=queue.Queue()
        self.stderr=tempfile.TemporaryFile(mode='w+b')
        try:
            self.proc=subprocess.Popen([str(exe),'-I','-B','-X','utf8',str(p.HOME/'engine'/'preview_worker.py')],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.stderr,
                creationflags=subprocess.CREATE_NO_WINDOW,cwd=p.HOME,env=env,encoding='utf8')
        except OSError as exc:
            self.stderr.close()
            self.stderr=None
            raise diag.Fault('ENV02',exc) from exc
        self.reader=threading.Thread(target=read_reply,args=(self.proc.stdout,self.box),daemon=True)
        self.reader.start()

    def solve(self,req):
        if not req.get('side'):p.validate(req['cfg'],req['ends'])
        # Guided replies include per-pin lead geometry, even when the jacket path is unchanged.
        key=json.dumps(req,allow_nan=False) if req.get('side') else json.dumps([req['ends'],req.get('bend_anchor'),
                        {k:v for k,v in req['cfg'].items() if k not in ('label','jacket','palette','avoid')
                         and (req['cfg'].get('boxes') or req['cfg'].get('lead_guides') or not k.startswith('map_'))}],allow_nan=False)
        if key in self.cache:
            self.cache[key]=self.cache.pop(key)
            return self.cache[key]
        if self.proc is not None and self.proc.poll() is not None:self.close()
        if self.proc is None:self.start()
        try:
            self.proc.stdin.write(json.dumps(req,allow_nan=False)+'\n')
            self.proc.stdin.flush()
            response=self.box.get(timeout=40 if req.get('side')=='seam50' else 12 if req.get('side')=='bare' else 4)
            if not response:
                self.stderr.seek(0,os.SEEK_END)
                self.stderr.seek(max(0,self.stderr.tell()-1600))
                lines=self.stderr.read().decode('utf-8',errors='replace').splitlines()
                detail=lines[-1][:240] if lines else f'結束碼 {self.proc.poll()}'
                raise diag.Fault('ENV03',detail)
            with diag.phase('RTE03'):
                data=json.loads(response)
                if not req.get('side') and not (isinstance(data,dict) and 'error' in data):verify_line(req,data)
        except queue.Empty:
            self.close()
            raise diag.Fault('RTE02','中心線預覽逾時，請重新調整參數。')
        except Exception:
            self.close()
            raise
        if 'error' in data:raise RouteIssue(data['error'],data.get('route_issue'))
        if len(self.cache)>=4:self.cache.pop(next(iter(self.cache)))
        self.cache[key]=data
        return data

    def close(self):
        proc,self.proc=self.proc,None
        self.cache.clear()
        if proc is None:return
        try:
            try:proc.stdin.close()
            except (OSError,ValueError):pass
            try:proc.wait(timeout=.35)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1)
        finally:
            self.reader.join(timeout=.5)
            proc.stdout.close()
            if self.stderr:
                self.stderr.close()
                self.stderr=None

CONTROL_KEYS=('rise','side','frontRise','frontSide','rearRise','rearSide')

def add_controls(inputs,C):
    inputs.addBoolValueInput('showLocal','顯示前後段微調',True,'',False)
    inputs.addBoolValueInput('resetOffsets','全部偏移歸零',False,'',False)
    labels=('整體彎曲','整體側移','前段彎曲','前段側移','後段彎曲','後段側移')
    for i,(k,label) in enumerate(zip(CONTROL_KEYS,labels)):
        field=inputs.addDistanceValueCommandInput(k,label,C.ValueInput.createByReal(0.))
        field.isEnabled=False
        if i>=2:field.isVisible=False
        field.minimumValue=-25.
        field.maximumValue=25.
        field.tooltip='選好兩端後拖曳箭頭或輸入距離。總長 0 時可用，填 0 復原此方向。'

def shift(inputs,cfg):
    if cfg['total'] or inputs.itemById('rise') is None:return
    fields=[inputs.itemById(k) for k in CONTROL_KEYS]
    p.need(all(f.isValidExpression for f in fields),'請輸入有效的走線偏移量。')
    offsets=[10*f.value for f in fields]
    if any(offsets[:2]):cfg['shift']=offsets[:2]
    if any(offsets[2:]):cfg['shoulders']=[offsets[2:4],offsets[4:6]]

class Live:
    def __init__(self,C,F,doc,inputs):
        self.C,self.F,self.doc,self.inputs=C,F,doc,inputs
        self.calc=Calculator()
        self.target=None
        self.point=None
        self.group=None
        self.lines=[]
        self.last=None
        self.graphics_error=None
        self.painted=False
        self.handles={}
        self.lead_handles={}
        self.lead_seeded=set()
        self.busy=False
        self.closed=False

    def clear(self):
        self.last=None
        self.graphics_error=None
        self.painted=False
        confirm=self.inputs.itemById('acceptNumericPreview')
        if confirm:
            confirm.isVisible=False
            confirm.value=False
        group=self.group
        self.group=None
        self.lines=[]
        if group is not None and group.isValid:
            try:group.isVisible=False
            finally:group.deleteMe()

    def visible(self):
        return (not self.closed and self.group is not None and self.group.isValid and self.group.isVisible
                and len(self.lines)==2 and all(line.isValid for line in self.lines))

    def close(self):
        if self.closed:return
        self.closed=True
        self.target=None
        self.handles.clear()
        try:self.clear()
        finally:self.calc.close()

    def controls(self,data=None):
        for i,k in enumerate(CONTROL_KEYS):
            field=self.inputs.itemById(k)
            active=data is not None and field.isVisible
            if active:
                origin=(data['origins'][i] if i<2 else data['shoulder_origins'][i//2-1][i%2])
                direction=data['directions'][i%2]
                old=self.handles.get(k)
                if not old or math.dist(origin,old[0])>1.e-6 or math.dist(direction,old[1])>1.e-7:
                    point=self.C.Point3D.create(*(v/10 for v in origin))
                    axis=self.C.Vector3D.create(*direction)
                    p.need(field.setManipulator(point,axis),'無法設定走線方向箭頭。')
                    self.handles[k]=(origin,direction)
            if field.isEnabled!=active:field.isEnabled=active
            if not active:self.handles.pop(k,None)

    def draw(self,app,root,req,data):
        C,F=self.C,self.F
        if self.last and self.last[1] is data and self.visible():
            # Pin maps and visibility toggles change the request, not the polyline.
            self.last=(req,data)
            return
        path=data['path']
        ends=req['ends']
        strips=[path,[ends[0]['center'],path[0],path[-1],ends[1]['center']]]
        if 'leads' in data:
            strips[1]=[pt for lead in data['leads'] for pair in zip(lead,lead[1:]) for pt in pair]
            for q in data['via']:
                for axis in ((1,0,0),(0,1,0),(0,0,1)):
                    strips[1].extend([p.add(q,axis,-1.5),p.add(q,axis,1.5)])
        if data.get('guide_details'):
            strips[1]=[]
            for d in data['guide_details']:
                for w in d['cores']:
                    strips[1].extend(pt for pair in zip(w['path'],w['path'][1:]) for pt in pair)
                q=d['cut']
                for axis in ((1,0,0),(0,1,0),(0,0,1)):
                    strips[1].extend([p.add(q,axis,-1.5),p.add(q,axis,1.5)])
        if self.group is not None and not self.visible():
            self.clear()
        if self.group is None:
            self.group=root.customGraphicsGroups.add()
            p.need(self.group is not None and self.group.isValid,'無法建立中心線預覽')
            self.group.isSelectable=False
            self.group.isChildrenSelectable=False
            self.group.isVisible=True
        for i,points in enumerate(strips):
            if i==1 and self.last and len(self.lines)==2 and 'leads' not in data and 'leads' not in self.last[1]:
                old=self.last[0]
                if old['ends']==ends and all(old['cfg'][k]==req['cfg'][k] for k in ('a','b')):
                    continue
            coords=F.CustomGraphicsCoordinates.create([v/10 for q in points for v in q])
            if len(self.lines)<=i:
                line=self.group.addLines(coords,[],i==0,[])
                p.need(line,'建立預覽線失敗')
                self.lines.append(line)
                line.isSelectable=False
                line.weight=4 if i==0 else 2
                rgb=(13,184,221) if not i else (238,149,39)
                line.color=F.CustomGraphicsSolidColorEffect.create(C.Color.create(*rgb,255))
            else:
                line=self.lines[i]
                line.coordinates=coords
        app.activeViewport.refresh()
        self.last=(req,data)

    def show(self,app,root,req):
        p.need(not self.closed and app.activeDocument==self.doc,'預覽文件已切換')
        fixed=bool(req['cfg']['total']) or p.guided(req['cfg'])
        if fixed:self.controls()
        try:
            data=self.calc.solve(req)
        except ValueError:
            # If a moved board invalidates a saved bend, use the unshifted
            # curve only to recover handles. Never approve a fallback route.
            if not fixed and (req['cfg'].get('shift') or req['cfg'].get('shoulders')):
                baseline={k:v for k,v in req['cfg'].items() if k not in ('shift','shoulders')}
                try:
                    self.controls(self.calc.solve(dict(req,cfg=baseline)))
                except ValueError:
                    self.controls()
            raise
        try:
            if not fixed:self.controls(data)
            self.draw(app,root,req,data)
        except Exception as exc:
            self.clear()
            self.controls()
            self.last=(req,data)
            self.graphics_error=diag.show('VIS01',exc)
            confirm=self.inputs.itemById('acceptNumericPreview')
            if confirm:confirm.isVisible=True
        else:
            self.graphics_error=None
            self.painted=True
            confirm=self.inputs.itemById('acceptNumericPreview')
            if confirm:
                confirm.isVisible=False
                confirm.value=False
        return data

    def approve(self,req):
        confirm=self.inputs.itemById('acceptNumericPreview')
        numeric=bool(self.graphics_error and confirm and confirm.isVisible and confirm.value)
        # Fusion can dispose preview graphics while switching into execute.
        diag.require(not self.closed and self.last and (self.painted or numeric),'VIS02',
               '先確認藍色中心線；若已算出數值但畫不出線，請先核對長度和孔位，再勾選確認。')
        last,data=self.last
        def physical(cfg):return {k:v for k,v in cfg.items() if k!='avoid'}
        diag.require(physical(last['cfg'])==physical(req['cfg']) and last.get('bend_anchor')==req.get('bend_anchor')
               and p.close(last['ends'],req['ends']),'REF01','位置或設定已變更，請重新預覽。')
        if req['cfg'].get('lead_guides'):
            p.check_core_bends(req['cfg'],data['guide_details'])
        return data['path']

def check_built(expected,report,guide_preview=None):
    actual=report.get('centerline',[])
    p.need(len(expected)==len(actual)==129 and all(math.dist(a,b)<.0001 for a,b in zip(expected,actual)),
           '建模路徑與先前預覽不符，未套用線束。')
    if guide_preview is not None:
        actual=report.get('lead_dimensions')
        p.need(isinstance(actual,list) and len(actual)==2,'STEP 未回傳兩端芯線長。')
        count=len(p.core_keys(report['request']['cfg']))
        p.need(len(guide_preview)==2,'預覽未回傳兩端芯線長。')
        for a,b in zip(guide_preview,actual):
            p.need(math.dist(a['cut'],b['cut'])<.002 and abs(a['length']-b['length'])<.02
                   and len(a['cores'])==len(b['cores'])==count and
                   all(x['pin']==y['pin'] and abs(x['length']-y['length'])<.05 for x,y in zip(a['cores'],b['cores'])),
                   'STEP 回讀剝口或逐芯長度與預覽不符，未套用。')
