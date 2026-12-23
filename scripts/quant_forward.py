"""Freeze a default-parameter cohort once and mark it against later verified closes."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
from statistics import fmean
import subprocess

from quant_archive import load_marks
from quant_market import CN

PERIODS=(5,10,20,60,120)


def freeze(obj,stamp,root,source):
    dest=root/'observations'/(obj['date']+'.json')
    if dest.exists():
        old=json.loads(dest.read_text())
        if not old.get('partial') or obj.get('partial'):
            return
        # Preserve the first preview as evidence. Only the first formal result is frozen.
        preview=root/'previews'/dest.name
        preview.parent.mkdir(exist_ok=True,parents=True)
        if not preview.exists():
            preview.write_bytes(dest.read_bytes())
    if stamp.date().isoformat()==obj['date'] and stamp.strftime('%H:%M')<'16:31':
        return
    js="""const {evaluate,rate,context,prepare}=require('./data/quant/model.js');
    const snap=JSON.parse(require('fs').readFileSync(0,'utf8'));
    prepare(snap);const rows=snap.rows;
    const signals=[];
    for(const r of rows){
      const h=evaluate(r),models=Object.keys(h).join('');
      if(!models)continue;
      const {score,available,grade,baseScore,launchScore,tradeScore,stage,review,pool,cycle,blocks}=rate(r,h);
      signals.push({code:r.code,name:r.name,models,score,available,grade,baseScore,launchScore,tradeScore,stage,review,pool,cycle,blocks,ratio:context(r).ratio,risk:context(r).risk});
    }
    console.log(JSON.stringify(signals.sort((a,b)=>b.score-a.score||b.available-a.available||a.code.localeCompare(b.code))));"""
    records=json.loads(subprocess.check_output(['node','-e',js],input=json.dumps(obj,allow_nan=False).encode()))
    entry=dict(date=obj['date'],snapshot=obj['updated'],asOf=stamp.isoformat(timespec='seconds'),
               source=source,model=hashlib.sha256(Path('data/quant/model.js').read_bytes()).hexdigest(),
               partial=bool(obj.get('partial')),checked=len(obj['checked']),pending=len(obj['unknown']),signals=records)
    dest.parent.mkdir(exist_ok=True,parents=True)
    dest.write_text(json.dumps(entry,ensure_ascii=False,separators=(',',':'))+'\n')


def compare(path):
    if not path or any(m is None for m in path):
        return '缺行情',None
    if path[0][1]>=path[0][3]:
        return '开盘涨停',None
    if path[-1][2]<=path[-1][4]:
        return '收盘跌停',None
    value=path[0][2]/path[0][1]
    for m in path[1:]:
        value*=m[2]/m[0]
    return '已观察',value*.998-1


def track(root,calendar):
    if not calendar or calendar!=sorted(set(calendar)):
        return
    cache={}
    for i,d in enumerate(calendar[:-1]):
        path=root/'observations'/(d+'.json')
        if not path.exists():
            continue
        obs=json.loads(path.read_text())
        if datetime.fromisoformat(obs['asOf'])>=datetime.fromisoformat(calendar[i+1]+'T09:15:00').replace(tzinfo=CN):
            continue
        dest=root/'outcomes'/(d+'.json')
        result=json.loads(dest.read_text()) if dest.exists() else {}
        for n in PERIODS:
            if i+n>=len(calendar) or str(n) in result:
                continue
            dates=calendar[i+1:i+n+1]
            for t in dates:
                if t not in cache:
                    cache[t]=load_marks(root/'prices'/(t+'.json'),t)
            observed={}
            excursions={}
            for row in obs['signals']:
                code=row['code']
                quotes=[cache[t].get(code) for t in dates]
                observed[code]=compare(quotes)
                if observed[code][1] is not None:
                    # Closing marks only. These are not intraday highs and lows.
                    curve=[0.,quotes[0][2]/quotes[0][1]-1]
                    for q in quotes[1:]:
                        curve.append((1+curve[-1])*q[2]/q[0]-1)
                    excursions[code]=[min(curve),max(curve)]
            valid=[x for _,x in observed.values() if x is not None]
            result[str(n)]=dict(entry=dates[0],exit=dates[-1],partial=obs['partial'],costBps=20,
                                count=len(valid),mean=fmean(valid) if valid else None,stocks=observed,closeRange=excursions)
        if result:
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n')
    report(root,calendar[-1])


def report(root,day):
    """No backfilled signals. Average daily basket returns for the last 120 matured cohorts."""
    from collections import defaultdict
    model=hashlib.sha256(Path('data/quant/model.js').read_bytes()).hexdigest()
    samples=defaultdict(list)
    formal=0
    for path in sorted((root/'observations').glob('????-??-??.json')):
        item=json.loads(path.read_text())
        if item.get('partial') or item['model']!=model or item['date']>day:
            continue
        formal+=1
        outcomes=root/'outcomes'/path.name
        if not outcomes.exists():
            continue
        signals=[r for r in item['signals'] if r.get('pool') and r['pool']!='短线事件']
        for n,x in json.loads(outcomes.read_text()).items():
            if x['partial'] or x['exit']>day:
                continue
            groups={'交易候选':[r for r in signals if r['pool']=='交易候选']}
            for j in (3,5,10):
                if len(signals)>=j:
                    groups['研究分前'+str(j)]=signals[:j]
            for name,rows in groups.items():
                if not rows:continue
                values=[x['stocks'][r['code']][1] for r in rows]
                bounds=[x.get('closeRange',{}).get(r['code']) for r in rows]
                usable=None not in values
                complete=usable and all(bounds)
                samples[int(n),name].append((fmean(values) if usable else None,
                          fmean(z[0] for z in bounds) if complete else None,
                          fmean(z[1] for z in bounds) if complete else None))
    rows=[]
    for (n,name),items in sorted(samples.items()):
        items=items[-120:]
        valid=[v for v,_,_ in items if v is not None]
        def avg(i):
            data=[row[i] for row in items if row[i] is not None]
            return round(fmean(data),6) if data else None
        rows.append(dict(n=n,label=name,valid=len(valid),total=len(items),mean=avg(0),
                         positive=fmean(v>0 for v in valid) if valid else None,low=avg(1),high=avg(2)))
    root.mkdir(exist_ok=True,parents=True)
    (root/'forward.json').write_text(json.dumps(dict(day=day,formal=formal,model=model,rows=rows),
                                             ensure_ascii=False,allow_nan=False)+'\n')
