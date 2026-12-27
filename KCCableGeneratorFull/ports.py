"""Native Generic solid -> housing port in the selected assembly occurrence's context."""
import math,json,itertools
from pathlib import Path
from hashlib import sha256
import os,subprocess

# Generic example cable, diameters in mm. No minimum R claimed.
#
CABLES={
    '28-3P':dict(title='28 AWG｜3 對／6 芯',awg=28,pairs=3,cores=6,wire=.70,od=4.10),
    '26-3P':dict(title='26 AWG｜3 對／6 芯',awg=26,pairs=3,cores=6,wire=.80,od=4.40),
    '28-6P':dict(title='28 AWG｜6 對／12 芯，實接 10 芯',awg=28,pairs=6,cores=12,wire=.70,od=5.20),
    'custom':dict(title='自訂｜6 芯',awg=None,pairs=None,cores=6,wire=None,od=None),
}

def check_cable(key):
    need(key in CABLES,'線材型式不明。')
    spec=CABLES[key]
    need(spec['cores']==len(CORES) or key=='28-6P','不支援此芯數。')
    return spec

HOME=Path(__file__).resolve().parent

def runtime_python():
    configured=os.environ.get('KC_CABLE_GENERATOR_PYTHON')
    return Path(configured).expanduser().resolve() if configured else HOME/'.runtime'/'Scripts'/'python.exe'
GROUP='KC_CableCommunityFull_geometry'
CM='KC_CableCommunityFull_connector'
CORES=('P1.C1','P1.C2','P2.C1','P2.C2','P3.C1','P3.C2')
IDS=tuple(side+'.'+key for side in 'AB' for key in CORES)+('Jacket',)
COVERS=('Housing.A','Housing.B')

# Consecutive pairs in electrical list order; identical on A and B.
PAIR_RGB = ('EF4444','22C55E','242830','808080','FACC15','B08968',
            '1684F8','F97316','9CA3AF','C026D3','38BDF8','F472B6')
LEGACY_DEFAULT_RGB = ('242830','F4F4EF','CF3432','168C52','FFCB2B','88472D')

def default_colors(cable_type):
    return PAIR_RGB if cable_type=='28-6P' else PAIR_RGB[:6]

def core_colors(cfg=None):
    cfg=cfg or {}
    return cfg.get('palette') or default_colors(cfg.get('cable_type'))


def board_port(end):
    return end.get('source') in ('Generic-C-rim-v1','Generic-6P-rim-v1','Generic-6P-side-v1')

def board_name(end):
    if end.get('source')=='Generic-6P-side-v1':return 'Generic-6P-horizontal'
    return 'Generic-6P-vertical' if end.get('source')=='Generic-6P-rim-v1' else f"Generic-C {end['count']}P"

def core_keys(cfg):
    return CORES+('P4.C1','P4.C2','P5.C1','P5.C2') if cfg.get('cable_type')=='28-6P' else CORES

def wire_roles(cfg):
    return tuple(side+'.'+key for side in 'AB' for key in core_keys(cfg))+('Jacket',)

def roles(ends,cfg=None):
    board=[board_port(e) for e in ends]
    need(len(board)==2 and board[0]==board[1],'兩端須使用相同定位方式')
    ids=wire_roles(cfg or {})
    return ids+COVERS if board[0] else ids
VOLUME={7:56.360638,10:76.775911,6:49.555547,8:63.165729,12:90.386094}
def need(test,why):
    if not test: raise ValueError(why)
def sub(a,b):return [x-y for x,y in zip(a,b)]
def add(a,b,k=1):return [x+k*y for x,y in zip(a,b)]
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def unit(v):
    h=math.hypot(*v)
    need(h>1e-6,'方向無法判定')
    return [x/h for x in v]
def mean(pts):return [sum(col)/len(pts) for col in zip(*pts)]

def route_request(ends,cfg,prior=None):
    """Keep a free bend's original chord in A's local coordinates across rebuilds."""
    req=dict(ends=ends,cfg=cfg)
    if cfg['total'] or not prior:return req
    anchor=prior.get('bend_anchor')
    if anchor is None:
        saved=prior['cfg']
        if not (any(saved.get('shift',[])) or any(map(any,saved.get('shoulders',[])))):return req
        a,b=prior['ends']
        chord=unit(sub(add(b['center'],b['exit'],saved['b']),add(a['center'],a['exit'],saved['a'])))
        x,y=a['row'],a['exit']
        anchor=[dot(chord,v) for v in (x,y,cross(x,y))]
    need(isinstance(anchor,list) and len(anchor)==3 and
         all(type(v) in (int,float) and math.isfinite(v) for v in anchor) and
         abs(math.hypot(*anchor)-1)<1e-4,'原彎曲方向資料異常，請檢查線束。')
    req['bend_anchor']=anchor
    return req

def remember_bends(rec,request,prior):
    """Inactive offsets never enter fixed-length requests or affect the solver."""
    cfg=rec['cfg']
    if not cfg['total']:
        if 'bend_anchor' in request and ('shift' in cfg or 'shoulders' in cfg):
            rec['bend_anchor']=request['bend_anchor']
        return
    if not prior:return
    old=prior['cfg']
    if old['total']:
        offsets=prior.get('free_offsets')
        anchor=prior.get('bend_anchor')
    else:
        offsets={k:old[k] for k in ('shift','shoulders') if k in old}
        anchor=route_request(prior['ends'],old,prior).get('bend_anchor')
    if offsets and anchor is not None:
        rec['free_offsets']=offsets
        rec['bend_anchor']=anchor

def same_settings(a,b):
    # Only distance controls go through Fusion's cm-to-mm round trip.
    def plain(cfg):return {k:v for k,v in cfg.items() if k not in ('shift','shoulders')}
    def offsets(cfg):
        front,rear=cfg.get('shoulders',[[0,0],[0,0]])
        return [*cfg.get('shift',[0,0]),*front,*rear]
    return plain(a)==plain(b) and math.dist(offsets(a),offsets(b))<1e-9

def same(a,b,eps=0.002):return abs(a-b)<eps
def clean(pts):
    unique=[]
    for p in pts:
        if all(math.dist(p,q)>.001 for q in unique): unique.append(p)
    return unique

def detect(volume,faces):
    # Each face is a set of inner loops. Edge direction and list order are arbitrary.
    backs=[];fronts=[]
    for loops in faces:
        if len(loops) not in VOLUME:continue
        if all(len(l)==8 for l in loops):backs.append(loops)
        if all(len(l)==4 and same(max(math.dist(a,b) for a,b in itertools.combinations(l,2)),math.sqrt(.32)) for l in loops):
            fronts.append(loops)
    need(len(backs)==len(fronts)==1,'請選 Generic 單排 6S、7S、8S、10S 或 12S 的完整外殼，無法辨識出線孔與對插孔。')
    rear=backs[0];n=len(rear)
    need(len(fronts[0])==n and abs(volume/VOLUME[n]-1)<.01,'孔數或外殼體積不符合 Generic')
    centers=[];slots=[]
    for pts in rear:
        key=[(a,b) for a,b in itertools.combinations(pts,2) if same(math.dist(a,b),.55)]
        # There are two width-0.55 edges. The extreme edge is furthest from the loop mean.
        need(len(key)==2,'出線窄槽尺寸不同')
        mid=mean(pts)
        key.sort(key=lambda pair:math.dist(mean(pair),mid))
        v=unit(sub(mean(key[1]),mean(key[0])))
        long=[p for p in pts if all(math.dist(p,q)>.002 for pair in key for q in pair)]
        centers.append(mean(long));slots.append(v)
    center=mean(centers);up=unit(mean(slots))
    front=[mean(loop) for loop in fronts[0]]
    out=unit(sub(add(center,up,-.37),mean(front)))
    # The mating holes are shifted away from the slots by 0.37 mm.
    row=unit(cross(up,out))
    need(abs(dot(up,out))<.002,'孔位朝向無法確認')
    out=unit(cross(row,up))
    for i in range(n):
        ref=add(center,row,1.25*(i-(n-1)/2))
        q=min(range(n),key=lambda j:math.dist(ref,centers[j]))
        need(math.dist(ref,centers[q])<.003 and dot(up,slots[q])>.9999,'出線孔節距或窄槽方向錯誤')
        for sign in (-1,1):
            for dx,dy in [(.5,-.75),(.5,.75),(.275,.75),(.275,1.1)]:
                point=add(add(ref,row,sign*dx),up,dy)
                need(min(math.dist(point,v) for v in rear[q])<.003,'出線孔輪廓不符')
        mate=add(add(ref,out,-4),up,-.37)
        need(min(math.dist(mate,v) for v in front)<.003,'對插孔位置不符')
    return dict(part=f'Generic-{n}S-1.25C',count=n,center=center,row=row,exit=out)

def world(port,transform):
    o=port['center'];center=transform(o)
    frame=[sub(transform(add(o,d)),center) for d in ([1,0,0],[0,1,0],[0,0,1])]
    need(abs(dot(cross(*frame[:2]),frame[2])-1)<1e-6,'不支援鏡射或縮放的接頭')
    return dict(port,center=center,**{k:unit(sub(transform(add(o,port[k])),center)) for k in ['row','exit']})

def close(a,b):
    return all(x.get('source')==y.get('source') and x['part']==y['part'] and all(math.dist(x[k],y[k])<1.e-5 for k in ('center','row','exit')) for x,y in zip(a,b)) and len(a)==len(b)==2

def pin(port,num):
    return add(port['center'],port['row'],(num-(port['count']+1)/2)*1.25)

def parse_map(text):
    try:return [int(x.strip()) for x in text.replace('，',',').split(',')]
    except ValueError:raise ValueError('請用逗號分隔六個腳位，例如 1,2,4,5,7,8')
def cut_frame(g):
    # In connector-local L,U,S; same reference planes for solver and Fusion handles.
    way=g.get('direction')
    start=g['via'][-1] if g['via'] else [0,g['straight'],0]
    if g.get('fold'):
        x=[0.,-1.,0.]
    elif 'basis' in g:
        x=unit(g['basis'])
    elif way:
        x=[0.,0.,0.]
        x['LUS'.index(way[0])]=1. if way[1]=='+' else -1.
    else:
        x=unit(sub(g['cut'],start))
    u=[0.,1.,0.] if abs(x[1])<.95 else [1.,0.,0.]
    y=unit(add(u,x,-dot(x,u)))
    z=cross(x,y)
    a,b=map(math.radians,g.get('aim',[0.,0.]))
    tilted=add([v*math.cos(a) for v in x],y,math.sin(a))
    aimed=add([v*math.cos(b) for v in tilted],z,math.sin(b))
    return (x,y),(tilted,z),aimed

def guided(cfg):
    return bool(cfg.get('via') or cfg.get('boxes') or cfg.get('shortest') or cfg.get('lead_turns') or cfg.get('lead_guides'))

# Static CAD fit, not a manufacturer limit or dynamic qualification.
# 26 AWG uses the same assumed inside mandrels, offset by its own radii.
ROUTE_R_PROFILES={
    '28-3P':(1.85,7.05,'樣品換算'),
    '26-3P':(1.90,7.20,'暫用換算，未實測'),
    '28-6P':(2.35,7.60,'KC 靜態樣品內側 R2／R5 換算'),
}

def route_r(key,flex=6.,jacket=10.):
    if key not in ROUTE_R_PROFILES:return flex,jacket
    a,b,_=ROUTE_R_PROFILES[key]
    return (a if flex==6. else max(a,flex),b if jacket==10. else max(b,jacket))

def core_limit(cfg):
    if cfg.get('route_r'):return route_r(cfg['cable_type'],cfg.get('flex',6),cfg.get('min_r',10))[0]
    return cfg.get('flex',6)

def jacket_limit(cfg):
    if cfg.get('route_r'):return route_r(cfg['cable_type'],cfg.get('flex',6),cfg.get('min_r',10))[1]
    if 'fit5' in cfg:
        need(cfg['fit5'] is True and cfg.get('kc_sample')=='KC-28-3P-static-v1' and cfg.get('layout_r')==1.85 and cfg.get('cable_type')=='28-3P' and cfg.get('min_r',10)==10 and cfg.get('od',4.10)==4.10 and cfg.get('path_lock'),'貼模僅限三對樣品靜態試畫，不能替換自訂外皮限制。')
        return 5.+cfg.get('od',4.10)/2
    return max(10,cfg.get('min_r',10))

def validate(cfg,ends):
    if 'route_r' in cfg:
        need(cfg['route_r']=='static-fit-v1' and cfg.get('path_lock') and
             cfg.get('cable_type') in ROUTE_R_PROFILES and
             not any(k in cfg for k in ('layout_r','fit5','kc_sample','flat_end')),
             '線材配線半徑只用於相符的線材固定路徑。')
    if 'flat_end' in cfg:
        need(cfg['flat_end'] in ('A','B') and cfg.get('kc_sample')=='KC-28-3P-static-v1' and not any(cfg.get(k) for k in ('fan_return','fan_free','sleeve','boxes')),'水平端僅限 KC 三對靜態試畫，不支援附加留料或套管。')
    if 'fit5' in cfg:jacket_limit(cfg)
    if cfg.get('cable_type')=='28-6P':
        need(cfg.get('path_lock') and not any(cfg.get(k) for k in ('fan_free','fan_return','layout_r','flat_end','sleeve','noJacket','lead_guides')), '6P 取10芯僅支援雙端鎖定路徑。')
        need(not cfg.get('palette') or len(cfg['palette'])==10,'6P 取10芯請用預設配色或十色。')
    import re
    if 'cable_type' in cfg:
        spec=check_cable(cfg['cable_type'])
        if spec['awg']:
            need(all(cfg.get(k,d)==spec[k] for k,d in [('wire',.7),('od',4.1)]),
                 '線材外徑與規格不符，請改用自訂。')
    def scalar(v,lo,hi):return type(v) in (int,float) and lo<=v<=hi
    def vector(v):return isinstance(v,list) and len(v)==3 and all(scalar(x,-1e6,1e6) for x in v)
    if 'kc_sample' in cfg:
        need(cfg['kc_sample']=='KC-28-3P-static-v1' and cfg.get('cable_type')=='28-3P' and cfg.get('wire',.7)==.7 and cfg.get('od',4.1)==4.1 and cfg.get('layout_r')==1.85,'樣品僅用 28 AWG 三對示意截面，單芯 Ø0.70、外皮 Ø4.10 mm；其他線材不可沿用。')
    if 'layout_r' in cfg:
        need(cfg.get('path_lock') and cfg.get('cable_type') in ('28-3P','26-3P') and cfg.get('flex',6)==6 and
             scalar(cfg['layout_r'],1.,6.) and not any(cfg.get(k) for k in ('avoid','boxes','sleeve','compact_illustration','noJacket')),
             '緊彎僅支援內建六芯、原模型分線設定 6、無套管的鎖定路徑；試畫中心 R 限 1–6 mm。')
    if 'path_lock' in cfg:
        pieces=cfg['path_lock']
        free=cfg.get('fan_free',{})
        extra=cfg.get('fan_return',{})
        need(isinstance(free,dict) and all(k in ('A','B') and scalar(v,4.5,84) for k,v in free.items()),'解絞軸向範圍 4.5–84 mm。')
        need(isinstance(extra,dict) and all(k in IDS and k!='Jacket' and k[0] in free and scalar(x,-110,110) and x!=0 for k,x in extra.items()),'留料芯別或角度錯誤。')
        for field in ('length_spread','free_max'):
            need(field not in cfg or scalar(cfg[field],0.,1000.),'長差及解絞限制需為非負數。')
        need(isinstance(pieces,list) and 1<=len(pieces)<=32 and all(isinstance(v,list) and len(v)==2 and
             isinstance(v[0],str) and len(v[1])==4 and all(vector(q) for q in v[1]) for v in pieces),'鎖定中心線格式錯誤。')
        for e,ctrl in zip(ends,(pieces[0][1],pieces[-1][1][::-1])):
            need(math.dist(e['center'],ctrl[0])<1.e-6 and dot(unit(sub(ctrl[1],ctrl[0])),e['exit'])>.99999999,'接頭已變動，請重畫骨架。')
        need(not guided(cfg) and not cfg['total'],'鎖定中心線不能改用其他路線。')
        need(all(math.dist(v[1][-1],w[1][0])<1e-7 for v,w in zip(pieces,pieces[1:])),'接合處斷開。')
    points,boxes=cfg.get('via',[]),cfg.get('boxes',[])
    need(isinstance(points,list) and len(points)<=24 and all(vector(q) for q in points),'最多 24 個必經點，每點請填 X,Y,Z。')
    need(isinstance(boxes,list) and len(boxes)<=24 and all(isinstance(b,list) and len(b)==2 and
         all(vector(q) for q in b) and all(a<c for a,c in zip(*b)) for b in boxes),'最多 24 個有效的避障外框。')
    need(isinstance(cfg.get('shortest',False),bool) and scalar(cfg.get('space',1),0,50)
         and scalar(cfg.get('flex',6),4,50) and scalar(cfg.get('min_r',10),10,250),
         '間隙 0–50、分線轉彎半徑 4–50、外被半徑下限 10–250 mm。')
    need(scalar(cfg.get('od',4.1),3.5,8) and scalar(cfg.get('wire',.7),.4,.80),
         '外被直徑限 3.5–8 mm，單芯含絕緣外徑限 0.4–0.80 mm。')
    need(isinstance(cfg.get('label',''),str) and re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]{0,60}',cfg.get('label','')),
         '線束名稱最多 60 字，請移除特殊符號。')
    for k,n in [('jacket',1),('palette',len(core_keys(cfg)))]:
        if k in cfg:
            seq=[cfg[k]] if n==1 else cfg[k]
            need(isinstance(seq,list) and len(seq)==n and all(isinstance(c,str) and re.fullmatch('[0-9A-Fa-f]{6}',c) for c in seq),
                 '外被需一色，芯線需六色。請用六位十六進位色碼。')
    shift=cfg.get('shift',[0.,0.])
    need(isinstance(shift,list) and len(shift)==2 and all(type(v) in (float,int) and abs(v)<=250 for v in shift),
         '兩個中心線偏移須在 ±250 mm 內')
    halves=cfg.get('shoulders',[[0.,0.],[0.,0.]])
    need(isinstance(halves,list) and len(halves)==2 and
         all(isinstance(pair,list) and len(pair)==2 and
             all(type(v) in (int,float) and abs(v)<=250 for v in pair) for pair in halves),
         '前、後段各需兩個 ±250 mm 內的偏移值')
    need(not cfg['total'] or not (any(shift) or any(map(any,halves))),
         '固定總長請使用彎向角，不能同時指定偏移。')
    manual=cfg.get('lead_turns',{})
    need(isinstance(manual,dict) and set(manual)<=set('ab'),'端部起彎設定格式錯誤。')
    for side,turn in manual.items():
        tag=side.upper()+' 端'
        need(isinstance(turn,dict) and set(turn)=={'straight','angle','azimuth'}
             and scalar(turn['straight'],4,95) and scalar(turn['angle'],1,80)
             and scalar(turn['azimuth'],-180,180),
             tag+'：直出 4–95 mm、轉角 1–80°、方向角 ±180°。')
        run=cfg[side]-turn['straight']-1.25
        need(run>0,tag+'：直出段太長，沒有空間轉彎。請加長分線或縮短直出段。')
        radius=run/(1.5*math.radians(turn['angle']))
        need(radius+1e-9>=cfg.get('flex',6),
             tag+f'：轉彎估算最小 R {radius:.1f} mm 低於設定；請加長分線、提早起彎或減小角度。')
    guides=cfg.get('lead_guides',{})
    need(isinstance(guides,dict) and set(guides)<=set('ab') and not (set(guides)&set(manual)),
         '同一端不能同時用剝口導引和角度起彎。')
    for side,g in guides.items():
        need(isinstance(g,dict) and set(g)-{'gather','direction','aim','fan','fold','node_dirs'}=={'straight','pin_straight','cut','via'} and
             ('fold' not in g or (g['fold'] is True and not g['via'] and g.get('gather') and
              not any(key in g for key in ('direction','aim','fan')))) and
             ('fan' not in g or (type(g['fan']) is int and 1<=g['fan']<=19 and not g.get('via') and 'gather' not in g)) and
             ('node_dirs' not in g or (isinstance(g['node_dirs'],list) and isinstance(g['via'],list)
              and 0<len(g['node_dirs'])==len(g['via']) and all(isinstance(d,dict)
              and set(d)<={'direction','aim','basis'} and ('basis' not in d or ('direction' not in d and vector(d['basis']) and dot(d['basis'],d['basis'])>1e-10)) and d.get('direction','U+') in ('U+','L+','L-','S+','S-')
              and ('aim' not in d or (isinstance(d['aim'],list) and len(d['aim'])==2 and all(scalar(x,-45,45) for x in d['aim'])))
              for d in g['node_dirs']))) and
             ('aim' not in g or (isinstance(g['aim'],list) and len(g['aim'])==2
              and all(scalar(v,-45,45) for v in g['aim']))) and
             ('direction' not in g or g['direction'] in ('U+','L+','L-','S+','S-')) and
             ('gather' not in g or scalar(g['gather'],6,40)) and scalar(g['straight'],1.25 if g.get('gather') else 4,95)
             and scalar(g['pin_straight'],1.25,90) and g['straight']-g['pin_straight']>=(0 if g.get('gather') or g.get('fan') else 4)
             and vector(g['cut']) and isinstance(g['via'],list) and len(g['via'])<=3
             and all(vector(v) for v in [*g['via'],g['cut']])
             and all(abs(x)<=120 for v in [*g['via'],g['cut']] for x in v),
             side.upper()+' 端：孔後不彎至少 1.25 mm，束軸直出須多留 4 mm 收束；剝口和最多三個導引點限局部 ±120 mm。')
    if cfg.get('staged'):
        need(cfg['staged'] is True and set(guides)==set('ab') and not
             (cfg.get('shortest') or cfg.get('boxes') or manual),
             '兩端分段模式只接受鎖定的兩端和手動必經點。')
    if guided(cfg):
        need(not cfg['total'],'手動起彎、必經點、避障與最短搜尋請將總長設為 0。')
        need(not (any(shift) or any(map(any,halves))),'使用手動起彎、必經點、避障或最短搜尋前請先將偏移歸零。')
    for i,k in enumerate('ab'):
        pins=cfg['map_'+k]
        need(len(pins)==len(set(pins))==len(core_keys(cfg)) and all(type(j)==int and 1<=j<=ends[i]['count'] for j in pins),
             f'{k.upper()} 端請選 {len(core_keys(cfg))} 個不同且有效的腳位')
        if cfg.get('path_lock'):need(14<=cfg[k]<=100,k.upper()+' 端剝除弧長需為 14 至 100 mm。')
        elif k not in guides:need(20<=cfg[k]<=100,k.upper()+' 端未開剝口導引：分線長度需為 20 至 100 mm。')
    need(cfg['total']==0 or 10<=cfg['total']-cfg['a']-cfg['b']<=500,'總長減去兩端分線後，外被主段需為 10 至 500 mm')
    need(-360<=cfg['bow']<=360,'彎向角需在 ±360°')
    cuts=[]
    lengths=[]
    for k,e in zip('ab',ends):
        if k in guides:
            frame=(e['row'],e['exit'],cross(e['row'],e['exit']))
            c=list(e['center'])
            for value,axis in zip(guides[k]['cut'],frame):c=add(c,axis,value)
            cuts.append(c)
            lengths.append(math.dist(c,e['center']))
        else:
            cuts.append(add(e['center'],e['exit'],cfg[k]))
            lengths.append(cfg[k])
    gap=math.dist(*cuts)
    return gap,gap+sum(lengths)

def check_core_bends(cfg,details):
    limit=cfg.get('flex',6)
    for k,v in zip('ab',details):
        if k not in cfg.get('lead_guides',{}):continue
        for c in v['cores']:
            r=c['radius']
            need(r is None or r+1.e-7>=limit,
                 f"{k.upper()} 端 {c['pin']} 孔估算 R {r:.1f} mm，小於 {limit:g} mm；請放寬導引路徑。")

def prepare(folder,request,*,layout=False):
    need(('layout_r' in request['cfg'])==layout,'試畫與正式生成不能混用。')
    validate(request['cfg'],request['ends'])
    folder=Path(folder).resolve()
    cfg=folder/'request.json'
    cfg.write_text(json.dumps(request,allow_nan=False),encoding='utf8')
    exe=runtime_python()
    need(exe.is_file(),'請執行本版 01_Setup_Dependencies.cmd')
    r=subprocess.run([str(exe),'-I','-B','-X','utf8',str(HOME/'engine'/'worker.py'),str(folder)]+(['--layout'] if layout else []),
        cwd=folder,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        timeout=180,creationflags=subprocess.CREATE_NO_WINDOW,encoding='utf8',errors='replace',
        env={k:v for k,v in os.environ.items() if not k.upper().startswith('PYTHON')})
    if r.returncode:raise ValueError((r.stderr or r.stdout or '本機建模未完成')[-900:].strip())
    report=json.loads((folder/'report.json').read_text(encoding='utf8'))
    step=folder/'cable.step'
    need(report['request']==request and sha256(step.read_bytes()).hexdigest()==report['sha256'],'回讀參數或 STEP 不符')
    check=report['qa']
    expected=roles(request['ends'],request['cfg'])
    need(check['matched_core_ends']==2*len(core_keys(request['cfg'])) and check['valid_solids']==len(expected) and (check['min_gap_lower_mm']>=0 if request['cfg'].get('path_lock') else check['min_gap_lower_mm']>0) and
         set(report['marks'])==set(expected) and check['mode']=='exterior' and check['arc_check']['absolute_error_mm']<=.001,'幾何檢查未通過')
    return report,step

def identify(faces,report):
    # Face coordinates are in assembly mm, face areas in mm².
    matches=[]
    for key,spec in report['marks'].items():
        if all(sum(math.dist(c,p)<.004 and abs(area-group['area'])<.002 for c,area in faces)==1
               for group in (spec,*spec.get('sides',[])) for p in group['points']):
            matches.append(key)
    need(len(matches)==1,'無法按端面辨識線束實體 '+str(matches))
    return matches[0]
