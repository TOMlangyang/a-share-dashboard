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
            observed={r['code']:compare([cache[t].get(r['code']) for t in dates]) for r in obs['signals']}
            valid=[x for _,x in observed.values() if x is not None]
            result[str(n)]=dict(entry=dates[0],exit=dates[-1],partial=obs['partial'],costBps=20,
                                count=len(valid),mean=fmean(valid) if valid else None,stocks=observed)
        if result:
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n')
