"""Summarize an existing study without fitting rules to the returns."""
import json
import sys
from pathlib import Path
from statistics import fmean
from quant_replay import PERIODS,stats


def describe(records):
    valid=[r['net'] for r in records if r['status']=='可计算']
    result=stats(records)
    up=[v for v in valid if v>0]
    down=[v for v in valid if v<0]
    if up and down:
        result['payoff']=-fmean(up)/fmean(down)
    if len(valid)>=2:
        result['trimmed']=fmean(sorted(valid)[:-1])
    return {k:round(v,6) if isinstance(v,float) else v for k,v in result.items()}


def summarize(result):
    data=result['records']
    sample=result['sample']
    scanned=[r for r in sample.values() if r['status']=='已扫描']
    short=[r for r in scanned if r['bars']<750]
    report=dict(start=result['start'],end=result['end'],costBps=result['costBps'],total=len(sample),
                scanned=len(scanned),short=len(short),shortHits=sum(r['hits']>0 for r in short),periods={})
    for n in PERIODS:
        rows=[r for r in data if r['period']==n]
        allrows=[r for r in rows if r['group']=='合并']
        groups={'全部':allrows,'触发时不足750日':[r for r in allrows if r['bars']<750]}
        for label in 'ABCDEGHIJ':
            groups[label]=[r for r in rows if r['group']==label]
        for year in sorted({r['date'][:4] for r in allrows}):
            groups[year+' 年']=[r for r in allrows if r['date'].startswith(year)]
        groups['2025 年前到期']=[r for r in allrows if r.get('exit','9999')<'2025']
        groups['2025 年起触发']=[r for r in allrows if r['date']>='2025']
        for a,b in [(0,40),(40,60),(60,80),(80,101)]:
            groups[f'{a}–{b-1} 分']=[r for r in allrows if a<=r['score']<b]
        report['periods'][n]={k:describe(items) for k,items in groups.items()}
    return report


if __name__=='__main__':
    out=summarize(json.loads(Path(sys.argv[1]).read_text()))
    Path('data/quant/replay/study.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':'))+'\n')
