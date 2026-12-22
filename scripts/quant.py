"""Compute sufficient statistics for every stock in the UI's adjustable range."""
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from collections import Counter

from quant_market import Market, Skip, LIST, QUOTE, universe, trade_day, now, risk_name

OUT=Path('quant-out')
STORE=Path('data/quant/snapshots')


def features(bars):
    dates,h,l,c,v,turn=zip(*bars)
    n=len(bars)
    if n<750 or any(a>=b for a,b in zip(dates,dates[1:])):
        raise ValueError('日期或数量异常')
    if min(l[-250:])<=0 or any(not (lo<=cl<=hi and vol>0 and
            all(map(math.isfinite,(hi,lo,cl,vol)))) for _,hi,lo,cl,vol,_ in bars):
        raise ValueError('价格或成交量异常')

    # i is exclusive. The comparison windows never include the volume spike.
    def avg(x,i,size=20):
        return sum(x[i-size:i])/size

    def quiet(i):
        return avg(v,i)/avg(v,i-20,120)

    def multiple(i):
        return v[i-1]/avg(v,i-1)

    def stable(i):
        return (min(l[i-20:i])>=.97*min(l[i-40:i-20])
                and avg(c,i)>=.97*avg(c,i-10))

    def zone(i):
        top=max(h[i-750:i])
        low=min(l[i-750:i])
        if top<=low or min(l[i-250:i])<=0:
            return None
        pos=100*(c[i-1]-low)/(top-low)
        dd=100*(1-c[i-1]/top)
        age=h[i-750:i][::-1].index(top)
        rebound=100*(c[i-1]/min(l[i-250:i])-1)
        if pos<=40.00000001 and dd>=24.99999999 and age>=60 and rebound<=40.00000001:
            return dict(pos=pos,dd=dd,age=age,reb=rebound)

    z=zone(n)
    if not z:
        return None
    price=c[-1]
    breaks=[]
    for i in range(n,max(749,n-16),-1):
        line=max(h[i-21:i-1])
        historical=zone(i)
        if not historical or c[i-1]<=line or multiple(i)<1.2 or quiet(i-1)>1:
            continue
        peak=max(h[i-1:])
        held=(n-i>=3 and min(c[i-1:])>=.98*line and price<=1.03*line
              and v[-1]<=v[i-1]*.5 and .9*peak<=price<=.97*peak)
        # Include failures too: the most recent qualifying breakout prevails.
        breaks.append(dict(**historical,days=n-i,line=line,held=held,
                           mult=multiple(i),quiet=quiet(i-1)))
    return dict(**z,price=price,pct=100*(price/c[-2]-1),mult=multiple(n),
                turn=None if None in turn[-20:] else avg(turn,n),
                q=quiet(n),q1=quiet(n-1),q5=quiet(n-5),
                previous=max(multiple(i) for i in range(n-10,n)),
                five=avg(v,n,5)/avg(v,n-5),
                box=(stable(n) and max(h[-60:])<=1.25*min(l[-60:])
                     and avg(c,n)<=1.03*avg(c,n-10)),
                strong=(stable(n-1) and 1.01*c[-2]<=price<=1.07*c[-2]
                        and price>avg(c,n) and price*2>=h[-1]+l[-1]-1e-9),
                rising=(stable(n-5) and 1.02*c[-6]<=price<=1.12*c[-6]
                        and avg(c,n)>avg(c,n-1)
                        and sum(c[j]>c[j-1] for j in range(n-5,n))>=3
                        and sum(v[j]>=1.2*avg(v,j) for j in range(n-5,n))>=3),
                breaks=breaks,closes=list(c[-60:]),volumes=list(v[-60:]))


def inspect(source,day,code,name):
    stage='行情'
    try:
        if risk_name(name,code):
            raise Skip('风险警示或退市')
        name,bars=source.quote(code,day)
        if (date.fromisoformat(day)-date.fromisoformat(bars[0][0])).days<1095:
            raise Skip('上市不足三年')
        f=features(bars)
        if not f:
            return '范围外',None
        stage='财报'
        equity,period,notice=source.equity(code,day)
        if equity<=0:
            return '归母净资产非正',None
        return '通过',dict(code=code,name=name,equity=round(equity/1e8,4),
                          period=period,notice=notice,**f)
    except Skip as e:
        return str(e),None
    except Exception as e:
        return stage+'待核验',dict(code=code,name=name,error=type(e).__name__)


def emit(k):
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a') as f:
            print(k+'=yes',file=f)


def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n',encoding='utf-8')


def validate(obj):
    day=date.fromisoformat(obj['date']).isoformat()
    if day!=obj['date'] or obj['schema']!=1:
        raise ValueError('快照日期或版本异常')
    stats=Counter(obj['stats'])
    size=sum(stats.values())
    checked=sum(stats[k] for k in ('范围外','通过','归母净资产非正','财报待核验'))
    finance=checked-stats['范围外']
    if (size<2200 or checked<.60*size or stats['行情待核验']>.08*size
            or stats['财报待核验']>.1*finance or len(obj['rows'])!=stats['通过']
            or not obj['rows']):
        raise ValueError(f'覆盖不足，保留旧快照 {stats}')


def retry_missing(previous, source, day, names):
    """Only replace unresolved rows. A failed retry cannot drop a known stock."""
    stats=Counter(previous['stats'])
    pending=[]
    for item in previous['unknown']:
        code=item['code']
        if code not in names:
            pending.append(item)
            continue
        status,row=inspect(source,day,code,names[code])
        if status.endswith('待核验'):
            pending.append(item)
            continue
        stats[item['stage']]-=1
        stats[status]+=1
        if status in ('通过','归母净资产非正','范围外'):
            previous['checked'].append(code)
        if status=='通过':
            previous['rows'].append(row)
    if len(pending)==len(previous['unknown']):
        return None
    previous.update(stats=stats,unknown=pending,updated=now().isoformat(timespec='minutes'))
    return previous


def scan():
    recheck=os.getenv('QUANT_RECHECK')=='yes'
    scheduled=os.getenv('GITHUB_EVENT_NAME')=='schedule'
    source=Market('.qcache',.5,refresh=recheck)
    clock=now()
    day=trade_day(source.fetch(QUOTE.format('sh000001',5)),clock)
    if clock.date().isoformat()!=day and os.getenv('GITHUB_EVENT_NAME')=='schedule':
        if clock.date().weekday()<5 and not (STORE/(day+'.json')).exists():
            raise RuntimeError('当日行情未就绪，请核对交易日')
        print('指数日期未切换，跳过',day)
        return
    dest=STORE/(day+'.json')
    # The initial scan can take over 30 minutes; scheduled runs are serialized.
    if (scheduled or os.getenv('GITHUB_EVENT_NAME')=='push') and dest.exists() and not recheck:
        previous=json.loads(dest.read_text())
        if not previous['unknown']:
            print('当日已完整，跳过补查',day)
            return
        print('仅补查待核验项',len(previous['unknown']))
        result=retry_missing(previous,source,day,universe(source.fetch(LIST)))
        if result:
            validate(result)
            save(OUT/'day.json',result)
            emit('fresh')
        return
    names=universe(source.fetch(LIST))
    emit('started')
    rows,unknown,checked=[],[],[]
    stats=Counter()
    codes=sorted(names)
    with ThreadPoolExecutor(max_workers=5) as pool:
        def job(k):
            return inspect(source,day,k,names[k])
        for start in range(0,len(codes),25):
            for code,(status,row) in zip(codes[start:start+25],pool.map(job,codes[start:start+25])):
                if status in ('范围外','通过','归母净资产非正'):
                    checked.append(code)
                stats[status]+=1
                if status=='通过':
                    rows.append(row)
                elif row:
                    unknown.append(dict(**row,stage=status))
            if start%100==0:
                print(day,sum(stats.values()),dict(stats))
            if source.blocked or stats['行情待核验']>len(codes)*.08 or (start==0 and stats['行情待核验']>=24):
                raise RuntimeError('行情服务异常，停止抓取')
    result=dict(schema=1,date=day,updated=now().isoformat(timespec='minutes'),
                stats=stats,rows=rows,unknown=unknown,checked=checked)
    validate(result)
    save(OUT/'day.json',result)
    emit('fresh')


def publish():
    obj=json.loads((OUT/'day.json').read_text())
    validate(obj)
    day=obj['date']
    dates=sorted([p.stem for p in STORE.glob('????-??-??.json')],reverse=True)
    if dates and dates[0]>day:
        raise ValueError('拒绝用较旧数据覆盖')
    dest=STORE/(day+'.json')
    if dest.exists():
        prev=json.loads(dest.read_text())
        if (len(prev['unknown'])<len(obj['unknown']) or
                {x['code'] for x in obj['unknown']}.intersection(prev['checked'])):
            raise ValueError('保留当日较完整的版本')
    save(dest,obj)
    dates=[day]+[d for d in dates if d!=day]
    for old in dates[60:]:
        (STORE/(old+'.json')).unlink()
    save(STORE/'index.json',dates[:60])


if __name__=='__main__':
    publish() if '--publish' in sys.argv else scan()
