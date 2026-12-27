"""Edit an explicitly selected middle span in a standalone native harness design."""
import copy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import adsk.core as C
from . import model as m, geometry_record as data
from .ports import need

def target(d):
    c=d.rootComponent
    raw=m.attr(c,data.KEY)
    need(raw,'請直接開啟包含線束資料的線束檔，不是原組立或 STEP。')
    packet=json.loads(raw)
    need(packet.get('schema')==1,'線束資料版本不支援。')
    s=packet['source']; cfg=s['cfg']; ends=s['ends']
    need(cfg.get('path_lock') and 'layout_r' not in cfg,'這個檔案沒有可編輯的正式走線。')
    features=[f for f in c.features.baseFeatures if m.attr(f,'role')=='exterior']
    expected=set(m.p.roles(ends,cfg))
    need(len(features)==1,'找不到唯一的原線束特徵。')
    f=features[0]
    b={m.attr(x,'role'):x for x in f.bodies}
    need(len(b)==f.bodies.count==len(expected) and set(b)==expected and
         all(x.isValid and x.isSolid for x in b.values()),'原線束實體的角色不完整，未修改。')
    return dict(raw=raw,packet=packet,feature=f,bodies=b)

def request(packet,index,delta):
    old=packet['source']
    req=copy.deepcopy(dict(ends=old['ends'],cfg=old['cfg']))
    need(len(delta)==3 and all(type(n) in (float,int) and math.isfinite(n) and abs(n)<=30 for n in delta) and any(delta),'請輸入非零位移，各軸限正負 30 mm。')
    pieces=req['cfg']['path_lock']
    need('layout_r' not in req['cfg'] and type(index) is int and len(pieces)<32 and 0<index<len(pieces)-1 and pieces[index][0].startswith('中段'),'只可選擇正式中段；接頭及原有接點不移動。')
    name,(a,b,c,d)=pieces[index]
    def mid(a,b):return [(x+y)*.5 for x,y in zip(a,b)]
    ab,bc,cd=mid(a,b),mid(b,c),mid(c,d)
    l,r=mid(ab,bc),mid(bc,cd)
    q=mid(l,r)
    def plus(v):return [a+b for a,b in zip(v,delta)]
    pieces[index:index+1]=[[name+'・前',[a,ab,plus(l),plus(q)]],[name+'・後',[plus(q),plus(r),cd,d]]]
    m.p.validate(req['cfg'],req['ends'])
    return req

def _bump(t,a):
    z=(4*(t-a)/(1-2*a)-2)
    u=abs(z)
    if u>=2:return (0.,0.)
    h=4/(1-2*a)*math.copysign(1,z)
    if u>=1:return ((2-u)**3/4,-3*(2-u)**2*h/4)
    return (1-1.5*u*u+.75*u**3,(-3*u+2.25*u*u)*h)

def _soft_request(src,index,delta,inset):
    req=copy.deepcopy(src)
    old=req['cfg']['path_lock']
    label,(a,b,c,d)=old[index]
    def dv(t):
        u=1-t
        pt=[u**3*x+3*t*u*u*y+3*t*t*u*z+t**3*w for x,y,z,w in zip(a,b,c,d)]
        dv=[3*(u*u*(y-x)+2*u*t*(z-y)+t*t*(w-z)) for x,y,z,w in zip(a,b,c,d)]
        v,k=_bump(t,inset)
        return m.p.add(pt,delta,v),m.p.add(dv,delta,k)
    stations=sorted({0.,1.,*(inset+(1-2*inset)*j/4 for j in range(5))})
    pieces=[]
    for s,t in zip(stations,stations[1:]):
        x,v=dv(s)
        y,w=dv(t)
        pieces.append([f'{label}・緩移{len(pieces)+1}',[x,m.p.add(x,v,(t-s)/3),m.p.add(y,w,-(t-s)/3),y]])
    need(pieces[0][1][0]==a and pieces[-1][1][-1]==d,'緩移未保留原接點。')
    mid=dv(.5)[0]
    original=[(a+3*b+3*c+d)/8 for a,b,c,d in zip(a,b,c,d)]
    need(math.dist(mid,m.p.add(original,delta))<1e-8,'緩移未符合指定中點。')
    old[index:index+1]=pieces
    m.p.validate(req['cfg'],req['ends'])
    return req


def prepare_preview(packet,index,delta,folder):
    intent=request(packet,index,delta)
    def solve(req,key):
        trial=folder/key
        trial.mkdir()
        report,_=m.p.prepare(trial,req)
        return report
    try:
        return intent,intent,solve(intent,'direct'),False
    except ValueError as exc:
        # Only retry known jacket-radius rejection, with the original hard
        # constraints and the same requested displacement. Do not retry I/O.
        reason=str(exc)
        radius_failure=(reason.startswith('中段外被｜') and ' R ' in reason and '未達' in reason
                        or reason.startswith(('外被實體曲線取樣 R','外被實體曲線未能確認 R')))
        if not radius_failure or math.hypot(*delta)>.5 or len(packet['source']['cfg']['path_lock'])>27:
            raise
        src=packet['source']
        raw=dict(ends=src['ends'],cfg=src['cfg'])
        for j,inset in enumerate((0.,.0625)):
            try:
                trial=_soft_request(raw,index,delta,inset)
                return intent,trial,solve(trial,f'soft{j}'),True
            except ValueError:
                pass
        raise

def checked(d,e):
    t=target(d)
    need(t['raw']==e['portable_raw'] and t['feature']==e['portable_feature'] and t['bodies']==e['portable_bodies'],'線束在預覽後已變更，請重新開啟命令。')
    return t

def apply(d,e):
    t=checked(d,e)
    src=t['packet']['source']
    rb=e['report']
    c=d.rootComponent
    f=t['feature']
    need(abs(rb['total']-e['portable_length'])<=.001,'幾何結果與預覽不符，未修改。')
    solids={k:v for k,v in e['solids'].items() if k not in m.p.COVERS}
    need(set(solids)==set(t['bodies'])-set(m.p.COVERS),'更新實體缺漏。')
    m.replace(d,f,solids)
    got={m.identify(b,rb):b for b in f.bodies}
    need(got==t['bodies'] and all(m.attr(b,'role')==k for k,b in got.items()),'原幾何參照或角色已變，取消此次套用。')
    packet=data.copy_record(dict(src,cfg=e['request']['cfg'],actual_total_mm=rb['total'],
                                 overview=rb.get('centerline',[])[::4]),t['packet'])
    m.tag(c,data.KEY,json.dumps(packet,separators=(',',':'),allow_nan=False))
    return f

def draw(d,grp,points,color):
    coords=m.F.CustomGraphicsCoordinates.create([v/10. for p in points for v in p])
    line=grp.addLines(coords,[],True,[])
    line.color=m.F.CustomGraphicsSolidColorEffect.create(C.Color.create(*color,255))
    line.weight=4

def native(app,cmd,hooks,enqueue):
    doc=app.activeDocument
    cmd.isExecutedWhenPreEmpted=False
    cmd.okButtonText='套用走線'
    cmd.cancelButtonText='取消'
    cmd.setDialogInitialSize(490,360)
    inputs=cmd.commandInputs
    t=target(m.ready(app,doc))
    packet=t['packet']
    choices=[(i,name) for i,(name,_) in enumerate(packet['source']['cfg']['path_lock'])
             if name.startswith('中段') and 0<i<len(packet['source']['cfg']['path_lock'])-1]
    need(choices,'這條線沒有可偏移的中段。')
    pick=inputs.addDropDownCommandInput('pr_span','要調整的中段',C.DropDownStyles.TextListDropDownStyle)
    for i,(_,name) in enumerate(choices):pick.listItems.add(name,i==0,'')
    fields=[inputs.addValueInput('pr_'+k,k+' 偏移','mm',C.ValueInput.createByReal(0)) for k in 'XYZ']
    preview=inputs.addBoolValueInput('pr_preview','檢查並預覽',False,'',False)
    status=inputs.addTextBoxCommandInput('pr_status','狀態','選一段並輸入位移。只移該段中點，原接點、接頭與剝長保留。',4,True)
    state={'approved':None,'grp':None}
    def clear():
        grp=state.pop('grp',None)
        if grp and grp.isValid:grp.deleteMe()
        state['approved']=None
    def snapshot():
        d=m.ready(app,doc)
        selected=pick.selectedItem
        need(selected,'請選中段。')
        return d,choices[selected.index][0],[v.value*10 for v in fields]
    class Change(C.InputChangedEventHandler):
        def notify(self,args):
            clear()
            if args.input.id!='pr_preview':
                status.text='未驗證。按「檢查並預覽」。'
                return
            try:
                d,index,delta=snapshot()
                e=dict(portable_raw=t['raw'],portable_feature=t['feature'],portable_bodies=t['bodies'])
                checked(d,e)
                status.text='正在檢查實體與彎曲半徑…'
                with TemporaryDirectory(prefix='KC_Portable_Route_') as directory:
                    intent,req,report,soft=prepare_preview(packet,index,delta,Path(directory))
                e.update(request=req,portable_intent=intent)
                need(report.get('centerline'),'沒有可顯示的中心線。')
                grp=d.rootComponent.customGraphicsGroups.add()
                state['grp']=grp
                grp.isSelectable=grp.isChildrenSelectable=False
                draw(d,grp,report['centerline'],(49,205,210))
                e['portable_length']=report['total']
                state['approved']=e
                status.text=f"通過：新走線 {report['total']:.3f} mm。青線是新路徑；原幾何尚未變動。"
                if soft:status.text+=" 已用緩移保留原接點與指定中點。"
                app.activeViewport.refresh()
            except Exception as exc:
                clear()
                status.text='原走線未修改。'+str(exc)+'\n可先縮小偏移量或改試相反方向，再按檢查並預覽。'
    class Validate(C.ValidateInputsEventHandler):
        def notify(self,args):
            args.areInputsValid=state['approved'] is not None
    class Execute(C.CommandEventHandler):
        def notify(self,args):
            try:
                d,index,delta=snapshot()
                req=request(packet,index,delta)
                e=state['approved']
                need(e is not None and e['portable_intent']==req,'請先預覽目前的位移。')
                checked(d,e)
                clear()
                enqueue(d,doc,[e])
            except Exception as exc:
                args.executeFailed=True
                args.executeFailedMessage=str(exc)
    class Destroy(C.CommandEventHandler):
        def notify(self,args):clear()
    for event,hook in ((cmd.inputChanged,Change()),(cmd.validateInputs,Validate()),(cmd.execute,Execute()),(cmd.destroy,Destroy())):
        hooks.append(hook);need(event.add(hook),'走線編輯事件無法註冊。')
