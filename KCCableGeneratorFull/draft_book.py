"""Local per-document drafts; no assembly mutation."""
import hashlib,json,tempfile
from pathlib import Path
from .ports import need

def path_for(doc):
    key=getattr(getattr(doc,'dataFile',None),'id',None)
    need(key,'請先存一次 Fusion 組立，才能保存和重開草稿。')
    return Path.home()/'Documents'/'HarnessLite-Drafts'/(hashlib.sha256(key.encode()).hexdigest()+'.json')

def read(doc):
    path=path_for(doc)
    if not path.exists():return {}
    data=json.loads(path.read_text(encoding='utf8'))
    need(data.get('schema')==1 and isinstance(data.get('drafts'),dict),'草稿檔格式不支援。')
    return data['drafts']

def write(doc,book):
    path=path_for(doc)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',delete=False,dir=path.parent,suffix='.tmp') as f:
            tmp=Path(f.name)
            json.dump(dict(schema=1,drafts=book),f,ensure_ascii=False,allow_nan=False)
        tmp.replace(path)
    finally:
        if tmp:tmp.unlink(missing_ok=True)

def consume(doc,entries):
    book=read(doc)
    for e in entries:
        data=book.get(e['draft_name'])
        if data and data.get('ready')==e['draft_ready']:data['ready']=None
    write(doc,book)
