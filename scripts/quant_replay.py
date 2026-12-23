"""Fixed-sample multi-model price/volume study. Run from the repository root with Node and Python 3.11."""
import argparse
import json
import math
import subprocess
from collections import Counter
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from statistics import fmean, median

from quant import features
from quant_market import Market, SINA_DAILY, SINA_FACTORS, symbol

SEED='v5-fixed-20261222-'
END='2026-12-22'
START='2021-12-23'
PERIODS=(5,10,20,60,120)


def download(root):
    root.mkdir(exist_ok=True,parents=True)
    source=Market(root,1)
    roster=root/'sample.json'
    if not roster.exists():
        frozen=Path('data/quant/replay/sample.json')
        if frozen.exists():
            roster.write_bytes(frozen.read_bytes())
        else:
            raise ValueError('缺少原始样本，禁止用今天的名单重抽')
    for sym in ['sh000300']+[symbol(k) for k in json.loads(roster.read_text())]:
        for kind,url in [('raw',SINA_DAILY.format(sym).replace('1250','1970')),
                         ('fac',SINA_FACTORS.format(sym))]:
            path=root/(sym+kind+'.json')
            if path.exists() or (kind=='fac' and sym=='sh000300'):
                continue
            data=source.fetch(url)
            if not data:
                raise ValueError('行情缺失 '+sym)
            path.write_text(json.dumps(data))


def series(raw,factors):
    if int(factors['total'])!=len(factors['data']):
        raise ValueError('因子数量')
    f=[(date.fromisoformat(x['d']).isoformat(),float(x['f'])) for x in factors['data']]
    if not f or any(not math.isfinite(v) or v<=0 for _,v in f) or any(a[0]<=b[0] for a,b in zip(f,f[1:])):
        raise ValueError('因子无效')
    bars=[]
    marks={}
    for r in raw:
        day=date.fromisoformat(r['day']).isoformat()
        if day>END or not float(r['volume']):
            continue
        factor=next((v for d,v in f if d<=day),None)
        o,h,l,c,v=(float(r[k]) for k in ('open','high','low','close','volume'))
        if (not factor or not all(math.isfinite(z) for z in (o,h,l,c,v)) or v<=0
                or not 0<l<=min(o,c)<=max(o,c)<=h or bars and day<=bars[-1][0]):
            raise ValueError('日线无效')
        # Factors enter only as ratios. Future splits/dividends cancel, no rounding to today's ticks.
        marks[day]=(o/factor,c/factor,o,c,factor)
        bars.append((day,h/factor,l/factor,c/factor,v/100,None))
    return bars,marks


def replay_rows(bars,marks,index,start=START):
    from quant_signals import technical
    from quant_context import compare
    benchmark={k:v[1] for k,v in index.items()}
    for end in range(1,len(bars)+1):
        day=bars[end-1][0]
        if day<start or day not in benchmark:
            continue
        # The historical simulation sees no data from later sessions.
        history=bars[:end]
        row=features(history)
        row.update(code='',date=day)
        row['research'].update(technical(history,marks[day][0]))
        compare(row,history,benchmark,{},[],[])
        yield row


def evaluate_rows(rows):
    js="""const {evaluate,rate}=require('./data/quant/model.js');
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    const out=[];
    for(const r of rows){
        const h=evaluate(r),m=Object.keys(h).join('');
        if(m)out.push([r.date,m,rate(r,h).score,r.research.sample]);
    }
    console.log(JSON.stringify(out));"""
    return json.loads(subprocess.check_output(['node','-e',js],input=json.dumps(list(rows),allow_nan=False).encode()))


def limit(price,ratio):
    return float((Decimal(str(price))*Decimal(ratio)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))


def outcome(days,i,n,marks,index,cost):
    if i+n>=len(days):
        return dict(status='未到期')
    entry,exit=days[i+1],days[i+n]
    dates=days[i:i+n+1]
    if any(d not in marks for d in dates):
        return dict(status='停牌或缺日线')
    prev,buy,sellprev,sell=[marks[d] for d in (days[i],entry,days[i+n-1],exit)]
    if prev[4]!=buy[4] or sellprev[4]!=sell[4]:
        return dict(status='交易端除权待核验')
    if buy[2]>=limit(prev[3],'1.10'):
        return dict(status='开盘涨停')
    if sell[3]<=limit(sellprev[3],'0.90'):
        return dict(status='收盘跌停')
    net=sell[1]/buy[0]*(1-cost/10000)-1
    bench=index[exit][1]/index[entry][0]-1
    return dict(status='可计算',entry=entry,exit=exit,net=net,benchmark=bench,excess=net-bench)


def cohort(hits,days,marks,index,cost,code,n):
    pos={day:i for i,day in enumerate(days)}
    locked=-1
    for d,models in hits:
        i=pos[d]
        if i<locked:
            continue
        result=outcome(days,i,n,marks,index,cost)
        # Reserve the entire window even when later observations prove incomplete.
        locked=i+n
        yield dict(code=code,date=d,models=models,period=n,**result)


def stats(records):
    valid=[r for r in records if r['status']=='可计算']
    out=dict(total=len(records),valid=len(valid),issues=dict(Counter(r['status'] for r in records if r['status']!='可计算')))
    if valid:
        out.update(stocks=len({r['code'] for r in valid}),avg=fmean(r['net'] for r in valid),
                   median=median(r['net'] for r in valid),positive=fmean(r['net']>0 for r in valid),
                   benchmark=fmean(r['benchmark'] for r in valid),excess=fmean(r['excess'] for r in valid),
                   outperform=fmean(r['excess']>0 for r in valid),worst=min(r['net'] for r in valid))
    return out


def run(root,cost=20):
    if not 0<=cost<10000:
        raise ValueError('成本异常')
    codes=json.loads((root/'sample.json').read_text())
    if len(codes)!=len(set(codes)):
        raise ValueError('重复股票')
    raw=json.loads((root/'sh000300raw.json').read_text())
    index={r['day']:(float(r['open']),float(r['close'])) for r in raw if r['day']<=END}
    days=list(index)
    if (days!=sorted(days) or days[-1]!=END or days[0]>START or
            len(days)!=sum(r['day']<=END for r in raw) or
            any(not math.isfinite(v) or v<=0 for pair in index.values() for v in pair)):
        raise ValueError('基准日期或价格异常')
    records=[]
    sample={}
    for code in codes:
        sym=symbol(code)
        try:
            bars,marks=series(*(json.loads((root/(sym+k+'.json')).read_text()) for k in ('raw','fac')))
            if bars and bars[-1][0]<START:
                sample[code]=dict(status='测试期无交易',bars=len(bars),last=bars[-1][0])
                continue
            if not bars:
                sample[code]=dict(status='无有效交易')
                continue
            hits=evaluate_rows(replay_rows(bars,marks,index))
            sample[code]=dict(status='已扫描',bars=len(bars),first=bars[0][0],last=bars[-1][0],hits=len(hits))
            for n in PERIODS:
                byday={d:(score,count) for d,_,score,count in hits}
                for key in ['合并',*sorted(set(''.join(v[1] for v in hits)))]:
                    subset=[(d,m) for d,m,_,_ in hits if key=='合并' or key in m]
                    for item in cohort(subset,days,marks,index,cost,code,n):
                        score,count=byday[item['date']]
                        records.append(dict(item,group=key,score=score,bars=count))
        except (OSError,TypeError,KeyError,ValueError) as exc:
            sample[code]=dict(status='待核验',reason=str(exc)[:90])
    return dict(start=START,end=END,costBps=cost,sample=sample,records=records,
                summary={str(n):stats([r for r in records if r['period']==n and r['group']=='合并']) for n in PERIODS})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('--download',action='store_true')
    parser.add_argument('--cost',type=float,default=20)
    args=parser.parse_args()
    if args.download:
        download(args.root)
    result=run(args.root,args.cost)
    print(Counter(x['status'] for x in result['sample'].values()),result['summary'])
    (args.root/'result.json').write_text(json.dumps(result,ensure_ascii=False,allow_nan=False))
