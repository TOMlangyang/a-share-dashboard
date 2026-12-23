"""Trading calendar, verified board events, sample breadth and peer comparisons."""
from collections import Counter,defaultdict
from pathlib import Path
from statistics import fmean
import gzip
import json
import math
from quant_market import QUOTE,history,parse_quote,symbol
from quant_signals import technical,pct,clean
from quant_risk import reports,load_reports
from quant_archive import verified_up,load_marks


def events(calendar,root=Path('data/history'),supplements=Path('data/quant/limits'),
           prices=Path('data/quant/snapshots/prices')):
    try:
        clues=json.loads((supplements/'leads.json').read_text())['days']
    except (OSError,KeyError,TypeError,ValueError):
        clues={}
    days=[]
    for day in calendar:
        try:
            a=json.loads((root/(day+'.json')).read_text())
            if a.get('status')!='verified' or a['date']!=day:
                raise ValueError()
            row={}
            for key in ('up','down','broken'):
                pool=a['stocks'].get(key)
                if isinstance(pool,list) and len(pool)==a['summary'].get(key):
                    table={item['code']:item for item in pool}
                    if len(table)==len(pool):
                        row[key]=table
            days.append(row)
        except (OSError,ValueError,KeyError,TypeError):
            days.append({})
        row=days[-1]
        if 'up' not in row:
            pool=verified_up(day,supplements/(day+'.json'))
            if pool:
                row['up']=pool
        if 'up' not in row or 'down' not in row:
            marks=load_marks(prices/(day+'.json'),day)
            if marks:
                row['marks']=marks
            if day in clues:
                row['leads']={k:set(v) for k,v in clues[day].items()}
    return days


def board_signal(code,days,calendar,bars):
    dates,h,l,c,v,_=zip(*bars)
    index={dt:i for i,dt in enumerate(dates)}
    def event(a,key):
        if key in a:
            return code in a[key]
        m=a.get('marks',{}).get(code)
        if m and key in ('up','down'):
            return m[2]==m[3 if key=='up' else 4]
        return None
    up=[event(a,'up') for a in days]
    down=[event(a,'down') for a in days]
    ups=[j for j,hit in enumerate(up) if hit]
    downs=[j for j,hit in enumerate(down) if hit]
    leads=[j for j,a in enumerate(days) if up[j] is None and code in a.get('leads',{}).get('up',())]
    broken=[j for j,a in enumerate(days) if code in a.get('broken',{})]
    q=dict(lastUp=min(ups,default=None),lastDown=min(downs,default=None),
           chain=max((days[j]['up'][code].get('streak',1) for j in ups if 'up' in days[j]),default=None),
           observed=sum(x is not None for x in up),upCount=len(ups),pendingUp=len(leads),
           pendingDown=sum(down[j] is None and code in a.get('leads',{}).get('down',()) for j,a in enumerate(days)))
    for n in (20,30,60,120,250):
        for key,idx in [('up',ups),('down',downs),('broken',broken)]:
            complete=(None not in up[:n] if key=='up' else None not in down[:n] if key=='down'
                      else all(key in a for a in days[:n]))
            if len(days)>=n and complete:
                q[key+str(n)]=sum(j<n for j in idx)
    q['repeat']=any(b-a>=5 for a in ups for b in ups if b<60)
    if ups:
        j=ups[0]
        i=index.get(calendar[j])
        if i is not None and i>=20 and 5<=j<=30:
            pull=100*(1-c[-1]/max(h[i:]))
            ratio=fmean(v[-3:])/v[i]
            prev=c[i-1]
            lo,hi=min(l[:i]),max(h[:i])
            if hi>lo:
                q.update(pull=pull,pullRatio=ratio)
                valid=(prev<=lo+.40*(hi-lo) and
                    v[i]>=2*fmean(v[i-20:i]) and 5<=pull<=15 and .3<=ratio<=.5
                    and min(c[i:])>=.98*min(l[i-20:i]) and not any(j<k<=j+60 for k in ups))
                if valid:
                    q['priorVerified']=sum(x is not None for x in up[j+1:j+61])
                    q['j']='已确认' if q['priorVerified']==60 and None not in up[:j] else '前60日待核验'
    if downs and 1<=downs[0]<=10:
        i=index.get(calendar[downs[0]])
        if i and c[-1]>=c[i-1] and min(l[i:])>=.97*l[i] and c[-1]>c[-2]:
            q['repair']=True
    if broken and 1<=broken[0]<=5:
        i=index.get(calendar[broken[0]])
        if i and len(c)>=21 and c[-1]>h[i] and c[-2]<=h[i] and v[-1]>=1.2*fmean(v[-21:-1]):
            q['recapture']=True
    return clean(q)


def broad(source,day):
    try:
        sym='sh000985'
        data=history(source.fetch(QUOTE.format(sym,300)),sym)
        dates=[r[0] for r in data]
        prices={r[0]:float(r[2]) for r in data}
        if dates[-1]==day and len(dates)>=250 and sorted(prices)==dates and all(
                p>0 and math.isfinite(p) for p in prices.values()):
            return prices
    except Exception as exc:
        print('中证全指暂缺',type(exc).__name__)
    return {}


def measures(bars):
    dates,h,l,c,v,t=zip(*bars)
    z={}
    if len(c)>1:
        z['green']=c[-1]>c[-2]
    for m in (20,60):
        if len(c)>=m:
            z['above'+str(m)]=c[-1]>fmean(c[-m:])
    if len(c)>=251:
        z.update(high=c[-1]>max(c[-251:-1]),low=c[-1]<min(c[-251:-1]))
    if len(c)>=10:
        z['amount']=sum(a*b for a,b in zip(c[-5:],v[-5:]))/sum(a*b for a,b in zip(c[-10:-5],v[-10:-5]))
    for n in (5,20,60,120):
        if len(c)>n:
            z[n]=(dates[-n-1],pct(c[-1],c[-n-1]))
    return z


def compare(row,bars,prices,wide,days,calendar):
    code=row['code']
    x=row['research']
    dates,h,l,c,v,t=zip(*bars)
    for n in (5,20,60,120):
        if len(c)<=n: continue
        start=dates[-n-1]
        ret=pct(c[-1],c[-n-1])
        x['ret'+str(n)]=round(ret,4)
        for key,ref in [('excess',prices),('wide',wide)]:
            if start in ref and dates[-1] in ref:
                x[key+str(n)]=round(ret-pct(ref[dates[-1]],ref[start]),4)
    if len(c)>=41 and prices and all(d in prices for d in dates[-41:]):
        daily=[(pct(c[i],c[i-1]),pct(prices[dates[i]],prices[dates[i-1]])) for i in range(-20,0)]
        for key,direction in [('defense',-1),('rally',1)]:
            values=[a-b for a,b in daily if direction*b>0]
            if values:
                x[key]=round(fmean(values),4)
        x['rsChange']=round(x['excess20']-pct(c[-21],c[-41])+pct(prices[dates[-21]],prices[dates[-41]]),4)
    if calendar:
        row['limits']=board_signal(code,days,calendar,bars)


def market_summary(sample,days):
    if not sample:
        return {}
    out={'size':len(sample)}
    for k in ('green','above20','above60','high','low'):
        values=[r[k] for r in sample.values() if k in r]
        if not values: continue
        number=sum(values)
        out[k]=number if k in ('high','low') else round(number*100/len(values),1)
    if not all(k in out for k in ('green','above20','above60')): return {}
    out['heat']=round(.4*out['green']+.3*out['above20']+.3*out['above60'])
    out['state']='偏强' if out['heat']>=65 else '偏弱' if out['heat']<=35 else '震荡'
    for key in ('up','down','broken'):
        if days and key in days[0]:
            out[key]=len(days[0][key])
    out['archives']=sum('up' in a for a in days)
    out['sessions']=len(days)
    return out


def peers(rows,sample,cap,groups,days):
    hot=Counter()
    if len(days)>=5 and all('up' in a for a in days[:5]):
        for a in days[:5]:
            for item in a['up'].values():
                sector=item.get('sector','')
                if sector:
                    hot[sector[:4]]+=1
    members=defaultdict(list)
    for code,g in groups.items():
        if g and code in sample:
            members[g].append(code)
    for row in rows:
        code=row['code']
        if code not in sample:
            continue
        x=row['research']
        group=groups.get(code)
        if hot and group:
            x['hot5']=hot[group[:4]]
        same=[k for k in members.get(group,[]) if k!=code]
        if len(same)>=10 and 20 in sample[code]:
            peers=[k for k in same if all(n in sample[k] and sample[k][n][0]==sample[code][n][0] for n in (5,20))]
            if len(peers)>=10:
                x['sectorN']=len(peers)
                x['sectorBreadth']=round(100*fmean(sample[k]['green'] for k in peers),2)
                x['sectorFlow']=round(fmean(min(5,sample[k]['amount']) for k in peers),3)
                for m in (5,20):
                    if x.get('wide'+str(m)) is not None:
                        x['sectorRS'+str(m)]=round(fmean(sample[k][m][1] for k in peers)-sample[code][m][1]+x['wide'+str(m)],3)
                if len(days)>=5 and all('up' in day for day in days[:5]):
                    x['sectorUp']=round(100*fmean(any(k in day['up'] for day in days[:5]) for k in peers),3)
                    x['sectorRepeat']=round(100*fmean(sum(k in day['up'] for day in days[:5])>=2 for k in peers),3)
        sizes=[k for k in cap if k!=code and .7<=cap[k]/cap[code]<=1.3] if code in cap else []
        for name,keys in [('peer',same),('size',sizes)]:
            for n in (5,20,60,120):
                if n not in sample[code]: continue
                start,ret=sample[code][n]
                perf=[sample[k][n][1] for k in keys if n in sample[k] and sample[k][n][0]==start]
                if n==20:
                    x[name+'Count']=len(perf)
                if len(perf)>=3:
                    x[name+str(n)]=round(ret-fmean(perf),4)
                else:
                    x.pop(name+str(n),None)


def enrich_lab(source,result,previous,prices,wide):
    day=result['date']
    rows={r['code']:r for r in result['rows']}
    calendar=sorted(wide or prices or {},reverse=True)[:250]
    if not calendar:
        try:
            calendar=[d for d in json.loads(Path('data/history_index.json').read_text())['sessions'] if d<=day][:250]
            if calendar[0]!=day:
                calendar=[]
        except (OSError,ValueError,KeyError,IndexError):
            calendar=[]
    days=events(calendar)
    sample,cap={},{}
    for code in result['checked']:
        sym=symbol(code)
        try:
            obj=json.loads(gzip.decompress((source.root/'quotes'/(code+'.json.gz')).read_bytes()))
            _,bars=parse_quote(obj,sym,day)
            if min(r[2] for r in bars[-251:])<=0:
                continue
            sample[code]=measures(bars)
            qt=obj['data'][sym]['qt'][sym]
            if len(qt)>45 and qt[45] and math.isfinite(float(qt[45])) and float(qt[45])>0:
                cap[code]=float(qt[45])
            if code not in rows:
                continue
            r=rows[code]
            if [b[3] for b in bars[-60:]]!=r['closes'] or [b[4] for b in bars[-60:]]!=r['volumes']:
                continue
            r['research'].update(technical(bars,float(history(obj,sym)[-1][1])))
            compare(r,bars,prices or {},wide,days,calendar)
        except Exception as exc:
            if code in rows:
                print('个股指标待补',code,type(exc).__name__)
    reports(source,list(rows.values()),previous,day)
    groups={k:r.get('finance',{}).get('group') for k,r in rows.items()}
    missing=[k for k in sample if not groups.get(k)]
    for i in range(0,len(missing),40):
        try:
            for r in load_reports(source,missing[i:i+40],day,'INCOME'):
                k=r['SECURITY_CODE']
                if not groups.get(k) and r.get('INDUSTRY_NAME') and r['NOTICE_DATE'][:10]<=day:
                    groups[k]=r['INDUSTRY_NAME'].rstrip('ⅠⅡⅢ')
        except Exception:
            break
    peers(rows.values(),sample,cap,groups,days)
    result['breadth']=market_summary(sample,days)
    print('扩展扫描',result['breadth'],'技术',sum('base' in r['research'] for r in rows.values()),
          '财务',sum(r.get('finance',{}).get('complete',False) for r in rows.values()),
          '同行',sum('peer20' in r['research'] for r in rows.values()))
