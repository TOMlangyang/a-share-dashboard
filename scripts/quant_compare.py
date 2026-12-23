"""Recompute ranks by session on fixed cohorts. Input folders use quant_replay.download."""
from collections import defaultdict
from statistics import fmean,median,pstdev
from pathlib import Path
import gzip,json,subprocess,sys,tempfile
from quant_replay import START,END,series,symbol,replay_rows,outcome
from portfolio_study import simulate


def rank(a):
    ordered=sorted(a)
    from bisect import bisect_left,bisect_right
    return [(bisect_left(ordered,v)+bisect_right(ordered,v))/2 for v in a]


def corr(a,b):
    x,y=rank(a),rank(b)
    if not pstdev(x)*pstdev(y):
        return None
    m,n=fmean(x),fmean(y)
    return fmean((i-m)*(j-n) for i,j in zip(x,y))/(pstdev(x)*pstdev(y))


JS="""const fs=require('fs'),{prepare,evaluate,rate}=require('./data/quant/model.js');
const base=process.argv[1];
const mi=JSON.parse(fs.readFileSync(base+'/market.json'));
const result={};
for(const file of fs.readdirSync(base).filter(a=>a.endsWith('.ndjson'))){
 const table={};
 for(const line of fs.readFileSync(base+'/'+file,'utf8').trim().split('\\n')){
   const r=JSON.parse(line);r.research.market=mi[r.date];
   (table[r.date]??=[]).push(r);
 }
 for(const [date,rows] of Object.entries(table)){
   const f=k=>rows.filter(a=>Number.isFinite(a.research[k]));
   const share=(a,fn)=>a.length?a.filter(fn).length/a.length:null;
   const vals=[share(rows.filter(a=>Number.isFinite(a.pct)),a=>a.pct>0),...['ma20','ma60'].map(k=>share(f(k),a=>a.price>a.research[k]))];
   const heat=vals.includes(null)?null:Math.round(40*vals[0]+30*vals[1]+30*vals[2]);
   prepare({rows,breadth:{heat}});
   const list=[];
   for(const r of rows){
     const h=evaluate(r);
     if(!/[A-J]/.test(Object.keys(h).join('')))continue;
     const t=rate(r,h);list.push([r.code,t.score]);
   }
   result[date]=list.sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]));
 }
}
console.log(JSON.stringify(result))"""


def simulate_scores(base,cache=None):
    index={r['day']:(float(r['open']),float(r['close'])) for r in json.loads((base/'sh000300raw.json').read_text()) if r['day']<=END}
    sessions=list(index)
    days=[d for d in sessions if d>=START]
    prices=[p[1] for p in index.values()]
    mode={d:sum(prices[i]>=fmean(prices[i-m+1:i+1]) for m in (20,60)) for i,d in enumerate(sessions) if i>=59}
    quotes,marks,paths=defaultdict(dict),{},{}
    roster=json.loads((base/'sample.json').read_text())
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)
        (path/'market.json').write_text(json.dumps(mode))
        for code in roster:
            files=[base/(symbol(code)+f+'.json') for f in ('raw','fac')]
            if not all(f.exists() for f in files):continue
            b,m=series(*(json.loads(f.read_text()) for f in files))
            if not b or b[-1][0]<START:continue
            marks[code]=m
            cachefile=cache/(code+'.gz') if cache else None
            if cachefile and cachefile.exists():
                rows=json.loads(gzip.decompress(cachefile.read_bytes()))
            else:
                rows=replay_rows(b,m,index)
            for r in rows:
                r['code']=code
                month=r['date'][:7]
                if month not in paths:paths[month]=(path/(month+'.ndjson')).open('w')
                paths[month].write(json.dumps(r,separators=(',',':'))+'\n')
            from quant_replay import limit
            for earlier,bar in zip(b,b[1:]):
                d=bar[0]
                if d<START:continue
                _,_,o,c,f=m[d]
                prev=earlier[3]*f
                quotes[d][code]=(prev,o,c,limit(prev,'1.10'),limit(prev,'.90'))
        for f in paths.values():f.close()
        signals=json.loads(subprocess.check_output(['node','-e',JS,temp]))
    result=dict(total=len(roster),actual=len(marks),start=START,end=END,periods={})
    for n in [5,20,60,120]:
        diffs=[];ics=[];count=0;wins=0;annual=defaultdict(list);tops=defaultdict(list)
        for i,d in enumerate(days):
            picks=signals.get(d,[])
            if len(picks)<2 or picks[0][1]==picks[1][1]:continue
            net=[outcome(days,i,n,marks[k],index,20).get('net') for k,_ in picks]
            if None in net:continue
            count+=1
            delta=net[0]-fmean(net[1:])
            diffs.append(delta);annual[d[:4]].append(delta)
            wins+=int(delta>0)
            for k in [1,3,5,10]:
                if len(net)>=k:tops[k].append(fmean(net[:k]))
            if len(net)>=5:
                ic=corr([a[1] for a in picks],net)
                if ic is not None:ics.append(ic)
        sim=simulate(days,quotes,signals,n)
        late=simulate([d for d in days if d>='2025'],quotes,signals,n)
        result['periods'][n]=dict(days=count,beat=wins/count if count else None,spread=fmean(diffs) if count else None,
            ic=fmean(ics) if ics else None,icDays=len(ics),icir=fmean(ics)/pstdev(ics) if ics and pstdev(ics) else None,
            tops={k:[len(a),fmean(a)] for k,a in tops.items()},years={y:[len(a),fmean(a)] for y,a in annual.items()},
            net=sim['net'],draw=sim['drawdown'],late=late['net'],entries=sim['counts'].get('入场',0))
    return result


if __name__=='__main__':
    cache=Path(sys.argv[2]) if len(sys.argv)>2 else None
    print(json.dumps(simulate_scores(Path(sys.argv[1]),cache),ensure_ascii=False,allow_nan=False))
