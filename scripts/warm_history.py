"""Stage missing daily history before the close without admitting intraday bars."""
from collections import Counter
from datetime import date
import gzip
import json
import math
import os
from pathlib import Path
import time
from urllib.error import HTTPError

from quant import balance
from quant_roster import current
from quant_market import SINA_DAILY,SINA_FACTORS,adjusted_rows
from quant_market import LIST, QUOTE, Market, Skip, now, risk_name, universe, history, symbol


def cutoff(index,clock):
    dates=[date.fromisoformat(r[0]) for r in history(index,'sh000001')]
    if dates!=sorted(set(dates)) or not dates or dates[-1]>clock.date():
        raise ValueError('指数日期无效')
    day=max(d for d in dates if d<clock.date())
    if (clock.date()-day).days>14:
        raise ValueError('指数日期异常')
    return day.isoformat()


def cached_day(root,code):
    p=root/'quotes'/(code+'.json.gz')
    try:
        obj=json.loads(gzip.decompress(p.read_bytes()))
        return history(obj,symbol(code))[-1][0]
    except (OSError,ValueError,KeyError,IndexError,TypeError,EOFError):
        return ''


def stage(obj,code,day,today):
    sym=symbol(code)
    qt=obj['data'][sym]['qt'][sym]
    if qt[2]!=code or risk_name(qt[1],code):
        raise ValueError('代码或名称异常')
    data=history(obj,sym)
    if any(a[0]>=b[0] for a,b in zip(data,data[1:])) or data[-1][0]>today:
        raise ValueError('日线顺序有误')
    bars=[r[:6] for r in data if r[0]<=day]
    if not bars or bars[-1][0]!=day:
        raise ValueError('上一收盘日缺失')
    for row in bars:
        date.fromisoformat(row[0])
        o,c,h,l,v=map(float,row[1:6])
        if not all(map(math.isfinite,(o,c,h,l,v))) or not l<=c<=h or v<0:
            raise ValueError('日线数据异常')
    # Staged records deliberately have no real-time quote. Only append_close
    # with a separately verified next-session close can promote them.
    return {'staged':True,'provider':'tencent','data':{sym:{'qfqday':bars}}}


def fallback(source,code,day,today):
    sym=symbol(code)
    daily=source.fetch(SINA_DAILY.format(sym))
    if not daily or daily[-1]['day']>today:
        raise ValueError('备用日期异常')
    daily=[r for r in daily if r['day']<=day]
    if not daily or daily[-1]['day']!=day:
        raise ValueError('备用上次收盘缺失')
    adj=source.fetch(SINA_FACTORS.format(sym))
    bars=adjusted_rows(day,daily,adj)
    return {'provider':'sina','staged':True,'data':{sym:{'qfqday':bars}}}


def warm(source,day,names,seconds):
    known=[]
    pending=[]
    for k,name in names.items():
        if not risk_name(name,k):
            (known if cached_day(source.root,k)>=day else pending).append(k)
    clock=now()
    deadline=time.monotonic()+min(seconds,max(0,14*3600+51*60-clock.hour*3600-clock.minute*60-clock.second))
    stats=Counter()
    print('历史截止',day,'已有',len(known),'缺少',len(pending))
    primary=0
    consecutive=0
    queue=balance(pending,known,clock.isoformat(timespec='minutes'))
    if not queue:
        print('历史已齐，等候收盘核验')
        return stats
    for code in queue:
        if time.monotonic()>=deadline or source.blocked:
            break
        try:
            obj=None
            if primary<3:
                try:
                    data=source.fetch(QUOTE.format(symbol(code),800))
                    obj=stage(data,code,day,clock.date().isoformat())
                    primary=0
                except (OSError,IndexError,ValueError,KeyError,TypeError):
                    primary+=1
                    stats['主源未取到']+=1
            if obj is None:
                obj=fallback(source,code,day,clock.date().isoformat())
                stats['备用日线']+=1
            path=source.root/'quotes'/(code+'.json.gz')
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_suffix('.tmp')
            tmp.write_bytes(gzip.compress(json.dumps(obj,allow_nan=False).encode(),compresslevel=2))
            tmp.replace(path)
            stats['已补']+=1
            if len(history(obj,symbol(code)))<250:
                stats['不足250日，照常缓存']+=1
            if stats['已补']%100==0:
                print('累计预存',stats['已补'],'剩余',len(pending)-stats['已补'])
            stats['沪' if code[0]=='6' else '深']+=1
            consecutive=0
        except Exception as exc:
            stats[str(exc.code) if isinstance(exc,HTTPError) else type(exc).__name__]+=1
            consecutive+=1
            if consecutive>=4:
                print('暂停本轮，保留进度')
                break
    summary=f"截至 {day}，已有缓存 {len(known)}，本轮 {dict(stats)}，剩余 {len(pending)-stats['已补']}。盘中数据不参与选股。"
    print(summary)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
            print(summary,file=f)
    if stats['已补'] and os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:
            print('fresh=yes',file=f)
    return stats


if __name__=='__main__':
    clock=now()
    if clock.strftime('%H:%M')<'14:50':
        source=Market('.qcache',1.25)
        day=cutoff(source.fetch(QUOTE.format('sh000001',8)),clock)
        names,_=current(source,clock)
        warm(source,day,names,10*60)
    else:
        print('已进入收盘时段，不与选股任务争用缓存')
