"""Daily mark-to-market validation of the dashboard signals. No orders are sent."""
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path
import argparse
import json
import statistics

from quant_market import CN, symbol
from quant_archive import load_marks
from quant_replay import limit, START, END, PERIODS, series, evaluate_rows, replay_rows


def simulate(days,quotes,signals,period,slots=10,cost=.001):
    """Buy next open. Cash released at a close is available on the next day only."""
    cash=1.
    positions={}
    records=Counter()
    daily=[]
    peak=1.
    worst=0.
    if days!=sorted(set(days)) or not days or slots<=0 or period<2 or not 0<=cost<1:
        raise ValueError('模拟设置无效')
    for i,day in enumerate(days):
        if i:
            picks=sorted(signals.get(days[i-1],[]),key=lambda r:(-r[1],r[0]))
            unit=(cash+sum(p[0] for p in positions.values()))/slots
            for code,score in picks:
                if len(positions)>=slots or cash<1e-10:
                    break
                if code in positions:
                    continue
                q=quotes.get(day,{}).get(code)
                if not q:
                    records['开盘不可核验']+=1
                    continue
                prev,o,c,ceiling,floor=q
                if o>=ceiling:
                    records['开盘涨停']+=1
                    continue
                spend=min(cash,unit)
                cash-=spend
                positions[code]=(spend/(1+cost),i+period-1,i)
                records['入场']+=1
        for code,(value,due,entered) in list(positions.items()):
            q=quotes.get(day,{}).get(code)
            if not q:
                records['缺行情持有日']+=1
                continue
            prev,o,c,ceiling,floor=q
            value*=c/(o if i==entered else prev)
            if i>=due and c>floor:
                cash+=value*(1-cost)
                del positions[code]
                records['退出']+=1
            else:
                if i>=due:
                    records['跌停顺延日']+=1
                positions[code]=(value,due,entered)
        nav=cash+sum(p[0] for p in positions.values())
        peak=max(nav,peak)
        worst=min(worst,nav/peak-1)
        daily.append((day,nav,len(positions)))
    return dict(net=daily[-1][1]-1,drawdown=worst,invested=statistics.fmean(r[2] for r in daily)/slots,
                open=len(positions),counts=dict(records),sessions=len(days))


def archived(root):
    # Actual board eligibility, industry and rank are frozen at the signal date.
    signals=defaultdict(list)
    quotes={}
    versions=set()
    for path in sorted((root/'prices').glob('????-??-??.json')):
        quotes[path.stem]=load_marks(path,path.stem)
    days=sorted(quotes)
    for day,following in zip(days,days[1:]):
        path=root/'observations'/(day+'.json')
        if not path.exists():
            continue
        row=json.loads(path.read_text())
        if row['partial'] or datetime.fromisoformat(row['asOf'])>=datetime.fromisoformat(following+'T09:15:00').replace(tzinfo=CN):
            continue
        if not all('stage' in r for r in row['signals']):
            continue
        versions.add(row['model'])
        signals[day]=[(r['code'],r['score']) for r in row['signals'] if r['stage']!='短线事件']
    if len(versions)!=1 or not signals:
        raise ValueError('没有同版、开盘前冻结的正式观察记录')
    days=[d for d in days if d>=min(signals)]
    calendar=json.loads(Path('data/history_index.json').read_text())['sessions']
    if days!=sorted(d for d in calendar if days[0]<=d<=days[-1]):
        raise ValueError('行情日历缺档，不能把缺失日视作休市')
    return days,quotes,signals


def fixed(root,hits=None):
    raw=json.loads((root/'sh000300raw.json').read_text())
    index={r['day']:(float(r['open']),float(r['close'])) for r in raw if r['day']<=END}
    days=[d for d in index if d>=START]
    quotes=defaultdict(dict)
    signals=defaultdict(list)
    for code in json.loads((root/'sample.json').read_text()):
        sym=symbol(code)
        bars,marks=series(*(json.loads((root/(sym+k+'.json')).read_text()) for k in ('raw','fac')))
        for before,d in zip(bars,bars[1:]):
            day=d[0]
            if day<START:
                continue
            adj_open,adj_close,o,c,factor=marks[day]
            prev=before[3]*factor
            quotes[day][code]=(prev,o,c,limit(prev,'1.10'),limit(prev,'.90'))
        events=hits[code] if hits is not None else evaluate_rows(replay_rows(bars,marks,index))
        for d,models,score,count in events:
            signals[d].append((code,score))
    return days,quotes,signals


def report(days,quotes,signals):
    result={}
    for name,sessions in [('全期',days),('2025年前',[d for d in days if d<'2025']),('2025年起',[d for d in days if d>='2025'])]:
        if not sessions:
            continue
        result[name]={n:simulate(sessions,quotes,signals,n) for n in PERIODS if len(sessions)>n}
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--study',type=Path,help='复用 quant_replay 下载的固定样本。默认使用正式归档。')
    args=parser.parse_args()
    dataset=fixed(args.study) if args.study else archived(Path('data/quant/snapshots'))
    print(json.dumps(report(*dataset),ensure_ascii=False,indent=2))
