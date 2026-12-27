"""V5 offline, read-only scenario viewer. Never changes the job or its approval."""
import json,math,re
from pathlib import Path

def require(ok,msg='V5 欄位缺漏或格式不符。'):
    if not ok:raise ValueError(msg)

def unique(items):
    result={}
    for k,v in items:
        require(k not in result)
        result[k]=v
    return result

def number(v,minimum=0):
    return type(v) in (float,int) and math.isfinite(v) and minimum<v<=100000

def read(filename):
    name=filename.strip().strip('"')
    path=Path(name)
    require(path.is_absolute() and not name.startswith(('\\','//')) and path.suffix.lower()=='.json' and ':' not in name[2:],'請輸入本機 V5 匯出的 JSON 絕對路徑。')
    with path.open('rb') as f:raw=f.read(4000001)
    require(len(raw)<=4000000,'檔案超過 4 MB，請分批匯出。')
    data=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique,parse_constant=lambda _:require(False))
    require(isinstance(data,list) and 0<len(data)<=500)
    result=[]
    for i,row in enumerate(data,1):
        try:result.append(parse(row))
        except (KeyError,ValueError,TypeError,OverflowError) as e:
            raise ValueError(f'第 {i} 組不適用。請核對 V5 單位、批次、分組與逐筆來源後重匯。') from e
    return result

def parse(r):
    require(type(r)==dict)
    def text(k):
        x=r[k];require(isinstance(x,(str,int)) and re.fullmatch(r'[^<>\x00-\x1f&]{1,90}',str(x).strip()))
        return str(x).strip()
    title=' / '.join(text(x) for x in ['線材ID','料號或規格'])
    if r['狀態']=='UNTESTED':return title+'｜未測',None
    require(r['狀態'] in ('MEASURED_STATIC','REVIEWED'))
    for k in ['AWG','對數','總芯數']:require(type(r[k])==int and number(r[k]))
    require(2*r['對數']==r['總芯數'])
    for k in ['實測單芯含絕緣Ø','束厚','束寬']:require(number(r[k]))
    if r.get('外皮Ø')!=None:require(number(r['外皮Ø']) and r['外皮Ø']>r['實測單芯含絕緣Ø'])
    require(str(r['治具版本']).upper() in ('V5','5','JIG5'))
    require(r['彎處'] in ('全散線','跨剝口','有外皮') and r['排列'] in ('保留對絞','拆絞平排','3+3錯層','其他錯層','單芯'))
    require(r['範圍'] in ('單芯','單對','整束') and r['形狀'] in ('直線','單彎','雙彎'))
    for k in ['試驗版本','治具版本','靜態條件']:text(k)
    for k in ['直出','剝長','角度°','中間直段','輕拉N']:
        if k in ('中間直段','輕拉N') and r[k] is None:continue
        require(number(r[k],-1.e-12))
    trials=r['逐筆來源']
    require(type(trials)==list and 0<len(trials)==r['已測數']<=500)
    ids=[];passed=[]
    for v in trials:
        require(all(v[k]==r[k] for k in '線材ID 形狀 角度° 直出 中間直段 剝長 彎處 排列 範圍 輕拉N 試驗版本 治具版本 靜態條件'.split()))
        require(v['結果'] in ('通過','未通過') and v['試驗ID'] and v['試驗ID'] not in ids)
        ids.append(v['試驗ID'])
        if v['實測模R'] is not None:require(number(v['實測模R']))
        if v['結果']=='通過':passed.append(v['實測模R'])
    require(ids==r['原試驗ID'] and len(passed)==r['通過數'])
    rs=sorted(set(x for x in passed if x is not None))
    require((rs or None)==r['已過實測R清單'])
    title+=f" 批{text('批次')}｜{r['總芯數']}芯 Ø{r['實測單芯含絕緣Ø']} 厚{r['束厚']}｜{r['排列']} {r['彎處']} {r['範圍']} {r['形狀']} 剝{r['剝長']}"
    require(all(isinstance(x,(str,int)) and re.fullmatch(r'[^<>\x00-\x1f&]{1,90}',str(x)) for x in ids))
    title+=f" 直出{r['直出']} {r['輕拉N'] if r['輕拉N'] is not None else '未量'}N {text('試驗版本')}/{text('治具版本')} {text('靜態條件')}"
    return title,r

def compare(row,spec,job,solve):
    require(row is not None,'未量測，請先完成本批次試驗再匯出。')
    require(row['總芯數']==6 and spec['cores']==6 and spec['awg']==row['AWG'],'芯數或 AWG 不符，請改選對應的六芯規格。')
    rs=row['已過實測R清單']
    wire=row['實測單芯含絕緣Ø'];od=row.get('外皮Ø')
    msg=f"不匹配／僅尺寸參考。未核對目標料號、批次、排列及靜態條件，禁止套用。V5 來源 {row['線材ID']}，長度 mm｜芯 Ø{wire}、束厚 {row['束厚']}、外皮 Ø{od if od else '未量'}。治具通過 R {rs or '無資料'}，非允許 R。排列及彎處未驗證匹配。"
    msg+=f" 試驗 {row['原試驗ID'][0]} 等 {len(row['原試驗ID'])} 筆。"
    if not od or not rs or row['範圍']!='整束':return msg+' 需整束、實測模 R 及外皮尺寸才可比較。'
    if job is None:return msg+' 先固定有外皮路徑再比較。'
    cfg=dict(job['cfg'],cable_type='custom',wire=wire,od=od)
    try:v=solve(dict(side='window',job=dict(job,cfg=cfg)))
    except ValueError as e:return msg+' 尺寸試算受限｜'+str(e)
    return msg+' 僅代入芯徑和外徑，現有模型試算｜'+v['bundle_note']+' 不套用至生成。'
