"""Generic geometric pin mapping only."""
import re
from . import ports as p
PARTS=(('a','A 端'),('b','B 端'))

COLORS=dict(zip(p.PAIR_RGB,('Red','Green','Black','White','Yellow','Brown','Blue','Orange','Gray','Purple','Light Blue','Pink')))

def pins(ends,cfg):
    """Rows sorted by the displayed end's hole number; no renumbering for orientation."""
    cores=p.core_keys(cfg)
    colors=cfg.get('palette') or p.default_colors(cfg.get('cable_type'))
    p.need((len(colors)==len(cores) or cfg.get('cable_type')=='28-6P' and len(colors)==12) and all(re.fullmatch(r'[0-9A-F]{6}',s) for s in colors),'請檢查芯線色碼。')
    p.need(len(ends)==2,'需兩端孔位資料。')
    maps=[cfg['map_'+side] for side,_ in PARTS]
    for (_,label),end,mapping in zip(PARTS,ends,maps):
        p.need(len(mapping)==len(set(mapping))==len(cores)
               and all(type(pin)==int and 1<=pin<=end['count'] for pin in mapping),
               f'{label}請填 {len(cores)} 個不同的有效孔號。')
    by_end={}
    for i,side in enumerate('AB'):
        table={pair[i]:dict(pin=pair[i],color=COLORS.get(rgb,'#'+rgb),rgb='#'+rgb,
                            pair=key.split('.')[0],other_pin=pair[1-i],state='Connected')
               for pair,key,rgb in zip(zip(*maps),cores,colors)}
        by_end[side]=[table.get(n,dict(pin=n,color='',rgb='',pair='',other_pin=None,state='NC'))
                      for n in range(1,ends[i]['count']+1)]
    return by_end

def table_text(rows,side):
    other='B' if side=='A' else 'A'
    return '\n'.join(f"{side}{row['pin']}  NC" if row['state']=='NC' else
                     f"{side}{row['pin']}  {row['color']} / {row['pair']} → {other}{row['other_pin']}" for row in rows)
