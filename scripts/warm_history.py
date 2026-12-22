"""One-time pre-open download of missing historical bars. Does not run screening."""
from collections import Counter
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import time

from quant_market import LIST, QUOTE, Market, Skip, now, risk_name, universe, trade_day, history, symbol


def cached_day(root,code):
    p=root/'quotes'/(code+'.json.gz')
    if not p.is_file():
        return ''
    try:
        obj=json.loads(gzip.decompress(p.read_bytes()))
        return history(obj,symbol(code))[-1][0]
    except (OSError,ValueError,KeyError,IndexError,TypeError,EOFError):
        return ''


def warm(source,day,names,limit=600):
    pending=[]
    for k,v in names.items():
        if not risk_name(v,k) and cached_day(source.root,k)!=day:
            pending.append(k)
    pending.sort(key=lambda code:hashlib.sha256((day+code).encode()).digest())
    stats=Counter()
    print('最近收盘日',day,'本轮开始时待补',len(pending))
    consecutive=0
    pauses=0
    deadline=time.monotonic()+26*60
    for i,k in enumerate(pending[:limit]):
        if (time.monotonic()>deadline or now().strftime('%H:%M')>='09:10'
                or source.blocked):
            break
        try:
            source.quote(k,day)
            stats['新增日线']+=1
            consecutive=0
        except Skip as exc:
            stats[str(exc)]+=1
            consecutive=0
        except Exception as exc:
            stats[type(exc).__name__]+=1
            consecutive+=1
            if source.blocked:
                print('服务要求暂停，保留本轮进度')
                break
            if consecutive>=6:
                if pauses>=2:
                    print('持续失败，暂停本轮')
                    break
                print('连续异常，暂停两分钟',type(exc).__name__,str(exc)[:80])
                time.sleep(120)
                pauses+=1
                consecutive=0
        if (i+1)%100==0:
            print(i+1,dict(stats))
    if source.blocked or consecutive>=6 or sum(stats.values())>=len(pending):
        Path('.qcache').mkdir(exist_ok=True)
        Path('stop-warm').touch()
    print('本轮缓存统计',dict(stats))
    return stats


if __name__=='__main__':
    clock=now()
    if clock.strftime('%H:%M')>='09:10':
        Path('stop-warm').touch()
    else:
        src=Market('.qcache',2)
        day=trade_day(src.fetch(QUOTE.format('sh000001',5)),clock)
        if date.fromisoformat(day)<clock.date():
            warm(src,day,universe(src.fetch(LIST)))
