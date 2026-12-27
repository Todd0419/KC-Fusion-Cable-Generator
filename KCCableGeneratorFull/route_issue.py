"""Bend diagnostics crossing the local solver/Fusion boundary, in assembly mm."""
import math


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def valid_issue(data):
    if not isinstance(data,dict) or data.get('kind') not in ('core','jacket'):
        return None
    fields=('kind','segment','index','station_mm','point','required_mm')
    if not all(k in data for k in fields):return None
    point=data['point']
    if not isinstance(point,list) or len(point)!=3 or not all(number(v) for v in point):return None
    if type(data['index']) is not int or data['index']<0:return None
    if not isinstance(data['segment'],str) or not 0<len(data['segment'])<=120:return None
    if not number(data['station_mm']) or data['station_mm']<0:return None
    if not number(data['required_mm']) or data['required_mm']<=0:return None
    if data['kind']=='jacket':
        radius=data.get('radius_mm')
        if not number(radius) or not 0<radius<data['required_mm']:return None
        fields+=('radius_mm',)
    else:
        if data.get('side') not in ('A','B') or not isinstance(data.get('key'),str):return None
        if type(data.get('pin')) is not int or data['pin']<=0:return None
        fields+=('side','key','pin')
    return {k:data[k] for k in fields}


def issue_from(exc):
    # Follow explicit wrappers without interpreting messages or unrelated context.
    seen=set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        issue=valid_issue(getattr(exc,'route_issue',None))
        if issue is not None:return issue
        exc=exc.__cause__
    return None


class RouteIssue(ValueError):
    def __init__(self,message,data):
        super().__init__(message)
        self.route_issue=valid_issue(data)


def issue_caption(issue):
    if issue['kind']=='core':
        target=f"{issue['side']} 端第 {issue['pin']} 孔線芯，標示為取樣位置"
    else:
        target='外被中心線最緊的取樣位置'
    return f"紅色十字：{target}（自 A 出口沿路徑 {issue['station_mm']:.2f} mm）。"
