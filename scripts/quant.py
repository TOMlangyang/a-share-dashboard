"""Compute sufficient statistics for every stock in the UI's adjustable range."""
import json
import math
from copy import deepcopy
import os
import sys
import hashlib
import time
from quant_context import broad,enrich_lab
from quant_archive import capture,load_marks
from quant_roster import current
from quant_info import research, enrich, market_context
from quant_market import parse_equity, batch_equity, history
from datetime import date
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from quant_market import Market, Skip, LIST, QUOTE, universe, trade_day, now, risk_name

OUT=Path('quant-out')
STORE=Path('data/quant/snapshots')


def features(bars):
    """Include every valid history. All offsets below are exclusive at i."""
    if not bars:
        raise ValueError('无有效日线')
    dates,h,l,c,v,turn=zip(*bars)
    n=len(bars)
    if any(a>=b for a,b in zip(dates,dates[1:])):
        raise ValueError('日期乱序')
    if any(not (0<lo<=cl<=hi and vol>0 and all(map(math.isfinite,(hi,lo,cl,vol))))
           for _,hi,lo,cl,vol,_ in bars):
        raise ValueError('价格或成交量异常')

    def avg(x,i,size=20):
        return sum(x[i-size:i])/size if i>=size else None

    def quiet(i):
        # Need 20 recent bars and a disjoint comparison period of at least 20.
        if i>=40:
            return avg(v,i)/avg(v,i-20,min(120,i-20))

    def multiple(i):
        if i>=21:
            return v[i-1]/avg(v,i-1)

    def stable(i):
        return i>=40 and min(l[i-20:i])>=min(l[i-40:i-20]) and avg(c,i)>=.97*avg(c,i-10)

    def zone(i):
        top=max(h[:i])
        low=min(l[:i])
        pos=100*(c[i-1]-low)/(top-low) if top>low else None
        return dict(pos=pos,dd=100*(1-c[i-1]/top),age=h[:i][::-1].index(top),
                    reb=100*(c[i-1]/min(l[max(0,i-250):i])-1),
                    rank=100*(sum(a<c[i-1] for a in c[:i])+.5*c[:i].count(c[i-1]))/i)

    price=c[-1]
    breaks=[]
    second=[]
    for j in range(n-1,max(19,n-17),-1):
        line=max(h[j-20:j])
        mult=multiple(j+1)
        if mult<1.2 or c[j]<=c[j-1]:
            continue
        history=zone(j)
        peak=max(h[j:])
        held=(n-j>=4 and min(c[j:])>=.98*line and price<=1.03*line
              and v[-1]<=v[j]*.6 and .9*peak<=price<=.97*peak)
        if c[j]>line:
            breaks.append(dict(**history,days=n-1-j,line=line,held=held,mult=mult,quiet=quiet(j)))
        if (3<=n-1-j<=15 and min(c[j+1:-1])>=max(.90*c[j],.98*line)
            and c[j]>line and min(c[j+1:-1])<c[j] and max(c[j+1:-1])<=h[j]
            and avg(v,n-1,n-j-2)<=.60*v[j] and price>h[j] and v[-1]>=1.5*avg(v,n-1,5)):
            second.append(dict(**history,days=n-1-j,line=line,high=h[j],mult=mult,quiet=quiet(j)))
    x=research(bars)
    x.update(quietRef=max(0,min(n-20,120)),second=second)
    if n>=2:
        x['before']=zone(n-1)
    if n>=6:
        x['before5']=zone(n-5)
    if n>=61:
        x['mult60']=v[-1]/avg(v,n-1,60)
    if n>=21:
        x['priorSpikes']=[round(multiple(i),5) for i in range(max(21,n-30),n)
                          if c[i-1]>c[i-2] and c[i-1]>=.5*(h[i-1]+l[i-1])]
    if n>=60:
        widths=[max(h[i-20:i])/min(l[i-20:i])-1 for i in (n-40,n-20,n)]
        x['widths']=[round(w*100,3) for w in widths]
        x['vcp']=(widths[0]>widths[1]>widths[2] and widths[2]<=.12 and
                  min(l[-60:-40])<min(l[-40:-20])<min(l[-20:]) and
                  avg(v,n,5)<=.5*avg(v,n,60) and price>=.95*max(h[-60:]))
    if h[-1]>l[-1]:
        x['closePos']=round(100*(price-l[-1])/(h[-1]-l[-1]),4)
    if n>=20:
        x['ma20']=avg(c,n)
    if n>=40:
        x['freshLow']=min(l[-5:])<min(l[-min(n,65):-5])*.98
    return dict(**zone(n),price=price,pct=100*(price/c[-2]-1) if n>=2 else None,
                mult=multiple(n),turn=avg(turn,n) if None not in turn[-20:] else None,
                q=quiet(n),q1=quiet(n-1),q5=quiet(n-5),
                previous=max(x.get('priorSpikes',[]),default=0),
                five=avg(v,n,5)/avg(v,n-5) if n>=25 else None,
                box=(stable(n) and max(h[-min(n,60):])<=1.25*min(l[-min(n,60):])
                     and avg(c,n)<=1.03*avg(c,n-10)),
                strong=(n>=21 and price>c[-2] and price>avg(c,n)),
                rising=(n>=25 and 1.02*c[-6]<=price<=1.15*c[-6] and avg(c,n)>avg(c,n-1)
                        and sum(c[j]>c[j-1] and v[j]>=1.2*avg(v,j) for j in range(n-5,n))>=3),
                research=x,breaks=breaks,closes=list(c[-60:]),volumes=list(v[-60:]))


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
    for prefix in ('6','0'):
        done=sum(k.startswith(prefix) for k in obj.get('checked',[]))
        todo=sum(r['code'].startswith(prefix) for r in obj.get('unknown',[]))
        if done<500 or todo>.1*(done+todo):
            raise ValueError(f'{prefix} 交易所覆盖不足，已查 {done} 待查 {todo}')
    if (size<2200 or checked<.60*size or stats['行情待核验']>.08*size
            or stats['财报待核验']>.1*finance or len(obj['rows'])!=stats['通过']
            or not obj['rows']):
        raise ValueError(f'覆盖不足，保留旧快照 {stats}')


def classify_price(source,code,day,local):
    name,bars=source.quote(code,day,local_only=local)
    f=features(bars)
    return ('候选',dict(code=code,name=name,provider=getattr(source,'providers',{}).get(code,'tencent'),**f)) if f else ('范围外',None)


def breakdown(exc):
    return type(exc).__name__+' '+str(exc).splitlines()[0][:90] if str(exc) else type(exc).__name__


def balance(queue,done,seed):
    # Bring the less-covered exchange up to parity, then alternate by fraction.
    pools=[[k for k in queue if k.startswith(prefix)] for prefix in ('6','0')]
    counts=[sum(k.startswith(prefix) for k in done) for prefix in ('6','0')]
    totals=[counts[i]+len(pool) for i,pool in enumerate(pools)]
    for pool in pools:
        pool.sort(key=lambda k:hashlib.sha256((seed+k).encode()).digest())
    ordered=[]
    while pools[0] or pools[1]:
        i=min((j for j in (0,1) if pools[j]),key=lambda j:counts[j]/totals[j])
        ordered.append(pools[i].pop())
        counts[i]+=1
    return ordered


def collect(source,day,names,previous,deadline,refresh=False):
    results={}
    errors=Counter()
    prior={r['code']:r for r in (previous or {}).get('rows',[])}
    known=set((previous or {}).get('checked',[]))
    nonpositive=set((previous or {}).get('nonpositive',[]))

    def reuse(k):
        if k in prior:
            return '通过',deepcopy(prior[k])
        return ('归母净资产非正' if k in nonpositive else '范围外'),None
    cached=[]
    queue=[]

    def miss(k,stage,why):
        errors[stage+' '+why]+=1
        results[k]=(stage,dict(code=k,name=names[k],stage=stage,reason=why if why=='尚未获取历史' else why.split()[0]))

    for k,name in names.items():
        if risk_name(name,k):
            results[k]=('风险警示或退市',None)
        elif k in known and not refresh:
            results[k]=reuse(k)
        elif (source.root/'quotes'/(k+'.json.gz')).exists():
            cached.append(k)
        else:
            queue.append(k)

    # Fast path for previous trading day. Re-use confirmed same-day cache on retries.
    print(day,'同日复用',len(known),'历史缓存',len(cached),'缺少历史',len(queue))
    for i in range(0,len(cached),50):
        batch=cached[i:i+50]
        if time.monotonic()<deadline:
            try:
                source.load_closes(batch)
            except Exception as exc:
                errors['收盘批次 '+breakdown(exc)]+=1
        for k in batch:
            try:
                results[k]=classify_price(source,k,day,True)
            except Skip as exc:
                results[k]=(str(exc),None)
            except Exception as exc:
                errors['需要历史 '+breakdown(exc)]+=1
                queue.append(k)

    # Spread new history requests across both exchanges and rotate failed names.
    seed=now().strftime('%Y%m%d%H%M')
    queue=balance(queue,results,seed)
    def fetch_one(k):
        if time.monotonic()>=deadline:
            return None
        try:
            return classify_price(source,k,day,False)
        except Skip as exc:
            return str(exc),None
        except Exception as exc:
            return '行情待核验',breakdown(exc)

    # Overlap I/O only. Market.fetch keeps per-provider request limits across workers.
    with ThreadPoolExecutor(max_workers=6) as pool:
        failures=0
        for i in range(0,len(queue),10):
            if time.monotonic()>=deadline:
                break
            batch=queue[i:i+10]
            if i%40==0 and hasattr(source,"load_closes"):
                try:
                    source.load_closes(queue[i:i+40])
                except Exception as exc:
                    errors['备用收盘核验 '+breakdown(exc)]+=1
            failed=0
            for k,res in zip(batch,pool.map(fetch_one,batch)):
                if res is None: continue
                if res[0]=='行情待核验':
                    failed+=1
                    miss(k,*res)
                else:
                    results[k]=res
            if i%100==0:
                print('补历史',i+len(batch),'/',len(queue),'异常',errors.most_common(3))
            failures=failures+1 if failed>=8 else 0
            if failures>=3 and (source.blocked or failures>=6):
                print('连续批次错误率偏高，暂停补历史，保留有效进度')
                break
    for k in queue:
        if k not in results:
            miss(k,'行情待核验','尚未获取历史')

    candidates=[k for k,(status,_) in results.items() if status=='候选']
    print('财报待查',len(candidates))
    fallback=12
    batches=[candidates[i:i+40] for i in range(0,len(candidates),40)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        financials=list(pool.map(lambda b: batch_equity(source,b,day),batches))
    for batch,reports in zip(batches,financials):
        for k in batch:
            try:
                if k in reports:
                    value,period,notice=parse_equity(reports[k],k,day)
                elif fallback>0:
                    fallback-=1
                    value,period,notice=source.equity(k,day)
                else:
                    raise ValueError('批量财报缺项')
                if value<=0:
                    raise Skip('归母净资产非正')
                row=results[k][1]
                row.update(equity=round(value/1e8,4),period=period,notice=notice)
                results[k]=('通过',row)
            except Skip as exc:
                results[k]=(str(exc),None)
            except Exception as exc:
                miss(k,'财报待核验',breakdown(exc))
    # A same-day outage must not undo a successful, verified observation.
    for k in known.intersection(results):
        if results[k][0].endswith('待核验'):
            results[k]=reuse(k)
    print('异常汇总',errors.most_common(12))
    stats=Counter(status for status,_ in results.values())
    rows=[r for status,r in results.values() if status=='通过']
    unknown=[r for status,r in results.values() if status.endswith('待核验')]
    checked=[k for k,(status,_) in results.items() if status in ('通过','归母净资产非正','范围外')]
    print('核验统计',dict(stats),'有效',len(checked),'待查',len(unknown))
    rejected=[k for k,(status,_) in results.items() if status=='归母净资产非正']
    print('分市场有效',Counter(k[0] for k in checked),'行情源',Counter(r.get('provider','tencent') for r in rows))
    return dict(schema=1,engine=2,date=day,nonpositive=rejected,updated=now().isoformat(timespec='minutes'),
                stats=stats,rows=rows,unknown=unknown,checked=checked)


def check_partial(obj):
    # A preview never enters the archive or replaces a validated daily snapshot.
    day=date.fromisoformat(obj['date'])
    checked=set(obj['checked'])
    codes={r['code'] for r in obj['rows']}
    stats=Counter(obj['stats'])
    unknown=[r['code'] for r in obj['unknown']]
    rejected=set(obj.get('nonpositive',[]))
    if (len(checked)!=len(obj['checked']) or len(unknown)!=len(set(unknown))
            or not rejected.issubset(checked) or rejected.intersection(codes)
            or len(checked)!=sum(stats[k] for k in ('通过','范围外','归母净资产非正'))
            or len(unknown)!=stats['行情待核验']+stats['财报待核验']):
        raise ValueError('快照分类或统计不一致')
    if (day.isoformat()!=obj['date'] or obj['schema']!=1 or sum(stats.values())<2200
            or len(checked)<100 or not codes or len(codes)!=len(obj['rows'])
            or len(codes)!=stats['通过'] or not codes.issubset(checked)
            or any(r['code'] in checked for r in obj['unknown'])):
        raise ValueError('有效样本不足，保留旧数据')


def changed(previous,result):
    for key in ('stats','partial','rechecked','breadth','roster','announcements'):
        if previous.get(key)!=result.get(key):
            return True
    for key in ('nonpositive','checked'):
        if set(previous.get(key,[]))!=set(result.get(key,[])):
            return True
    for key in ('rows','unknown'):
        if {r['code']:r for r in previous[key]}!={r['code']:r for r in result[key]}:
            return True
    return False


def scan():
    clock=now()
    scheduled=os.getenv('GITHUB_EVENT_NAME')=='schedule'
    quick=os.getenv('QUANT_BOOTSTRAP')=='yes'
    if quick and '09:15'<=clock.strftime('%H:%M')<'15:01':
        print('盘中部署，保留上次收盘快照')
        return
    source=Market('.qcache',.65)
    for span in (5,8,150):
        try:
            idx=source.fetch(QUOTE.format('sh000001',span))
            if len(history(idx,'sh000001'))<2: raise ValueError('交易日不足')
            break
        except (OSError,ValueError,KeyError,TypeError):
            if span==150: raise
    day=trade_day(idx,clock)
    dates=history(idx,'sh000001')
    source.prev_date=dates[-2][0]
    if scheduled and clock.date().isoformat()!=day:
        print('指数未更新或休市，跳过',day)
        return
    dest=STORE/(day+'.json')
    preview=STORE/'partial.json'
    previous=None
    for path in (dest,preview):
        if path.exists():
            candidate=json.loads(path.read_text())
            if candidate['date']==day and candidate.get('engine')==2:
                previous=candidate
                break
    # Recheck once after 16:31, even if an intermediate retry was delayed.
    refresh=bool(previous and clock.strftime('%H:%M')>='16:31'
                 and not previous.get('rechecked'))
    if (previous and not refresh and not previous['unknown'] and scheduled
            and previous.get('breadth',{}).get('up') is not None
            and all(r.get('industry') and 'base' in r.get('research',{}) and r.get('finance') and (r['research'].get('sample',0)<=60 or 'excess60' in r['research'])
                    for r in previous['rows'])):
        print('当日已完成')
        return
    source.refresh=refresh
    names,origins=current(source,clock)
    emit('started')
    # A cold cache needs enough time to bootstrap a meaningful batch.
    warm=sum(1 for _ in (source.root/'quotes').glob('*.json.gz'))>=150
    # Keep the first publication short. Subsequent runs spend the remaining budget filling missing history.
    seconds=180 if warm and (not previous or len(previous.get('unknown',[]))<=80) else 13*60
    deadline=time.monotonic()+seconds
    try:
        prices=market_context(source,day)
    except Exception:
        prices=None  # retry after the scan
    wide=broad(source,day)
    result=collect(source,day,names,previous,deadline,refresh)
    result['roster']=origins
    # Use previous verified industry labels and same-period reported figures across days.
    metadata=previous
    if not metadata:
        recent=sorted(STORE.glob('????-??-??.json'),reverse=True)
        for path in [preview,*recent[:1]]:
            if path.exists():
                cached=json.loads(path.read_text())
                if cached['date']<day and (date.fromisoformat(day)-date.fromisoformat(cached['date'])).days<=7:
                    metadata=cached
                    break
    enrich(source,result,metadata,prices)
    enrich_lab(source,result,metadata,prices,wide)
    from quant_news import add_news
    add_news(source,result,now(),previous)
    result['rechecked']=bool(refresh or (previous or {}).get('rechecked'))
    check_partial(result)
    try:
        validate(result)
    except ValueError:
        if dest.exists():
            raise
        result['partial']=True
        print('数据仍不完整，仅发布已核验的部分样本')
    # Save per-security close and exchange bands regardless of available history.
    marks_path=STORE/'prices'/(day+'.json')
    existing=load_marks(marks_path,day)
    if not quick or previous is not None:
        missing=[k for k,name in names.items() if not risk_name(name,k) and
                 (refresh or k not in existing) and ('sh' if k.startswith('6') else 'sz')+k not in source.closes]
        for i in range(0,len(missing),50):
            try:
                source.load_closes(missing[i:i+50])
            except Exception as e:
                print('涨跌停价待补',breakdown(e))
                break
    obs=capture(source,names,day)
    marks=obs['marks']
    new_mark=any(existing.get(k)!=v for k,v in marks.items())
    if marks:
        obs['sessions']=sorted(wide or prices or {})[-125:]
        save(OUT/'marks.json',obs)
    if previous and len(result['checked'])<len(previous['checked']):
        raise ValueError('同日核验范围缩小，保留原快照')
    if previous and not refresh and not new_mark and not changed(previous,result):
        print('没有新增核验结果')
        return
    save(OUT/'day.json',result)
    emit('fresh')


def publish():
    obj=json.loads((OUT/'day.json').read_text())
    check_partial(obj)
    day=obj['date']
    dates=sorted([p.stem for p in STORE.glob('????-??-??.json')],reverse=True)
    if dates and dates[0]>day:
        raise ValueError('拒绝用较旧数据覆盖')
    dest=STORE/(day+'.json')
    preview=STORE/'partial.json'
    if obj.get('partial'):
        if dest.exists():
            raise ValueError('当日已有正式快照')
        if preview.exists():
            old=json.loads(preview.read_text())
            if old['date']>day or (old['date']==day and (len(old['unknown'])<len(obj['unknown'])
                    or {x['code'] for x in obj['unknown']}.intersection(old['checked']))):
                raise ValueError('保留更完整的快照')
        save(preview,obj)
        return
    validate(obj)
    if dest.exists():
        prev=json.loads(dest.read_text())
        if (len(prev['unknown'])<len(obj['unknown']) or
                {x['code'] for x in obj['unknown']}.intersection(prev['checked'])):
            raise ValueError('保留当日较完整的版本')
    save(dest,obj)
    preview.unlink(missing_ok=True)
    dates=[day]+[d for d in dates if d!=day]
    for old in dates[60:]:
        (STORE/(old+'.json')).unlink()
    save(STORE/'index.json',dates[:60])


def publish_marks():
    path=OUT/'marks.json'
    if path.exists():
        day=json.loads((OUT/'day.json').read_text())['date']
        dest=STORE/'prices'/(day+'.json')
        marks=load_marks(path,day)
        if marks:
            save(dest,dict(date=day,marks={**load_marks(dest,day),**marks}))


if __name__=='__main__':
    if '--publish' in sys.argv:
        publish()
        publish_marks()
        from quant_forward import freeze,track
        obj=json.loads((OUT/'day.json').read_text())
        save(STORE.parent/'stamp.json',dict(date=obj['date'],updated=obj['updated']))
        freeze(obj,now(),STORE,os.getenv('GITHUB_RUN_ID','local'))
        if (OUT/'marks.json').exists():
            calendar=json.loads((OUT/'marks.json').read_text()).get('sessions',[])
            if calendar and calendar[-1]==obj['date']:
                track(STORE,calendar)
    else:
        scan()
