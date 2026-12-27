"""User-initiated, local clipboard report. No upload or assembly mutation."""
import json,math,os,re,subprocess
from pathlib import Path
from . import ports as p, tails42 as tails

def clean(s):
    s=str(s or '')
    s=re.sub(r"(?im)^.*(?:[A-Z]:[\\/]|file://|(?:https?://)|urn:adsk|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}).*$","[含帳號或路徑的行已省略]",s)
    return s[:4200]

def build(s, cable, fields, ui):
    a=s.refs.get('A')
    origin=a[1]['center'] if a else [0.,0.,0.]
    axes=tails.basis(a[1]) if a else [[1,0,0],[0,1,0],[0,0,1]]
    def vec(x):return [round(p.dot(x,d),7) for d in axes]
    def pt(x):return vec(p.sub(x,origin))
    def rad(n):return round(n,6) if n is not None and math.isfinite(n) else None
    g=s.inputs.itemById
    astrip,bstrip=fields['a'],fields['b']
    locked=s.path
    length=locked['length'] if locked else None
    ends={}
    for i,k in enumerate('AB'):
        if k not in s.refs:continue
        port=s.refs[k][1]
        row=dict(center=pt(port['center']),exit=vec(port['exit']),pin_row=vec(port['row']),pin_count=port['count'],source=port.get('source'),done=bool(s.done43[i]),pins=fields.get(k))
        if s.draft and s.active42 and len(s.refs)==2:
            row['tail_legs_mm_deg']=[[round(v,7) if j<3 else round(math.degrees(v),4) for j,v in enumerate(data)] for data in [*tails.frozen(s,i),tails.current(s,i)]]
            rd=s.report46.get(k)
            if rd:row['live_r']=dict(segment=rd['index'],approx_mm=rad(rd['radius']),required_mm=rd['limit'])
        ends[k]=row
    try:remaining=round(length-float(astrip)-float(bstrip),6) if length is not None else None
    except (ValueError,TypeError):remaining=None
    try:core,jacket,profile=tails.limits(s);limits=[core,jacket]
    except (ValueError,TypeError):limits=fields.get('r')
    try:version=json.loads(Path(__file__).with_name('HarnessLite.manifest').read_text(encoding='utf-8-sig'))['version']
    except (OSError,ValueError,KeyError):version='unknown'
    report=dict(version=version,coordinate_frame='A 出口原點，軸 [孔排、出線軸×孔排、出線軸]；mm',stage=s.step,cable=cable,
                r_core_jacket_mm=limits,settings=fields.get('settings',{}),strip_mm=[astrip,bstrip],centerline_mm=rad(length),remaining_jacket_mm=remaining,minimum_jacket_mm=10,
                has_verified_preview=bool(s.verified),confirmed_ends=ends,
                guide_points=[pt(q) for q in s.draft[1]] if s.draft and a else [],
                locked_cubics=[[name,[pt(q) for q in c]] for name,c in locked['parts']] if locked and a else [],
                notes=[clean(x) for x in ui if x],
                last_generation_failure=saved_issue(getattr(s,'doc',None)))
    offer=getattr(s,'seamOffer50',None)
    if offer:
        opt=offer['opt']
        report['seam_preview']=dict(status='preview_only' if opt.get('partial') else 'verified_candidate',
            length_delta_mm=rad(opt.get('delta')),jacket_r_mm=rad(opt.get('after',{}).get('radius')),
            issue=clean(opt.get('issue')),
            candidate_cubics=[[name,[pt(q) for q in c]] for name,c in opt['parts']] if a else [])
    return 'HARNESSLITE_DIAGNOSTIC_V1\n'+json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2)

def clipboard(text):
    exe=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'clip.exe'
    p.need(exe.is_file(),'找不到 Windows 剪貼簿程式。')
    done=subprocess.run([str(exe)],input=text.encode('utf-16'),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=4,
               creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=False)
    p.need(done.returncode==0,'Windows 剪貼簿未接受資料；請再按一次。')

_last=None

def saved_issue(doc):
    return _last[1] if _last and _last[0]==doc else None

def forget_issue(doc):
    global _last
    if _last and _last[0]==doc:_last=None

def remember_issue(doc,issue,entry=None):
    global _last
    safe=dict(issue=clean(issue))
    try:
        if entry and entry.get('request'):
            request=entry['request'];cfg=request['cfg'];a,b=request['ends']
            axes=tails.basis(a)
            def axis(v):return [round(p.dot(v,d),7) for d in axes]
            def point(v):return axis(p.sub(v,a['center']))
            safe['cable']=cfg.get('cable_type')
            safe['strip_mm']=[cfg.get(k) for k in 'ab']
            safe['r_core_jacket_mm']=[cfg.get('layout_r',p.core_limit(cfg)),p.jacket_limit(cfg)]
            safe['path']=[[name,[point(q) for q in c]] for name,c in cfg.get('path_lock',[])]
            safe['B_pose_from_A']=[point(b['center']),axis(b['exit']),axis(b['row'])]
            safe['pins']=[cfg.get('map_a'),cfg.get('map_b')]
    except (ValueError,TypeError,KeyError):
        pass
    _last=(doc,safe)
