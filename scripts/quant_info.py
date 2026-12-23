"""Supplemental industry / concept labels and point-in-time price statistics."""
import math
import statistics
from urllib.parse import urlencode

from quant_market import QUOTE, history, main_board

REPORT='https://datacenter-web.eastmoney.com/api/data/v1/get?'
FIELDS='SECURITY_CODE,BOARD_NAME,BOARD_TYPE,BOARD_LEVEL,BOARD_RANK,IS_PRECISE,IS_HIDE,BOARD_CODE'


def boards(source,codes):
    if not codes or len(codes)>25 or not all(main_board(k) for k in codes):
        raise ValueError('板块代码范围异常')
    items=','.join('"'+k+'"' for k in codes)
    args=dict(reportName='RPT_F10_CORETHEME_BOARDTYPE',columns=FIELDS,
              filter=f'(SECURITY_CODE in ({items}))',pageSize=500,
              sortColumns='SECURITY_CODE,BOARD_CODE',sortTypes='1,1')
    rows=[]
    expected=None
    for page in range(1,7):
        result=source.fetch(REPORT+urlencode(dict(args,pageNumber=page)))['result']
        if not result or int(result['pages'])>6:
            raise ValueError('未取得完整的板块分页')
        if result.get('count') is not None:
            count=int(result['count'])
            if expected is not None and count!=expected:
                raise ValueError('板块分页有变化')
            expected=count
        rows.extend(result['data'])
        if page>=int(result['pages']):
            break
    if expected is not None and len(rows)!=expected:
        raise ValueError('板块数据不完整')
    out={}
    for k in codes:
        relevant=[r for r in rows if r['SECURITY_CODE']==k and r.get('BOARD_NAME')
                  and str(r.get('IS_HIDE'))!='1']
        industries=[r for r in relevant if r.get('BOARD_TYPE')=='行业']
        concepts=[r for r in relevant if str(r.get('IS_PRECISE'))=='1' and not r.get('BOARD_TYPE')]
        if not industries and not concepts:
            continue
        inds=sorted(industries,key=lambda r:int(r.get('BOARD_LEVEL') or 0),reverse=True)
        industry=inds[0]['BOARD_NAME'].rstrip('ⅠⅡⅢ') if inds else ''
        themes=list(dict.fromkeys(r['BOARD_NAME'] for r in sorted(concepts,key=lambda r:int(r.get('BOARD_RANK') or 999))
                                  if r['BOARD_NAME']!=industry))
        out[k]={'industry':industry,'themes':themes}
    return out


def research(bars):
    dates,h,l,c,v,_=zip(*bars)
    price=c[-1]
    ma=lambda n,lag=0: statistics.mean(c[len(c)-lag-n:len(c)-lag])
    size=len(c)
    means=[ma(n) for n in (5,10,20,30,60) if n<=size]
    peak=size-1-h[::-1].index(max(h))
    floor=min(l[:peak],default=0)
    up=sum(v[i] for i in range(max(1,size-20),size) if c[i]>c[i-1])
    down=sum(v[i] for i in range(max(1,size-20),size) if c[i]<c[i-1])
    pivots=range(max(2,size-248),size-2)
    peaks=[h[i] for i in pivots if h[i]>price and h[i]==max(h[i-2:i+3])]
    lows=[l[i] for i in pivots if l[i]<price and l[i]==min(l[i-2:i+3])]
    data=dict(sample=size,runup=100*(h[peak]/floor-1) if floor>0 else None,
              spread=100*(max(means)/min(means)-1) if len(means)>=2 else None,
              lift=100*(min(l[-20:])/min(l[-40:-20])-1) if size>=40 else None,
              slope=100*(ma(60)/ma(60,20)-1) if size>=80 else None,
              ma60=ma(60) if size>=60 else None,
              longSlope=100*(ma(250)/ma(250,60)-1) if size>=310 else None,
              upShare=100*up/(up+down) if size>=21 and up+down else None,
              support=max(lows,default=None),resistance=min(peaks,default=None),
              supports=sorted(set(lows),reverse=True)[:2],resistances=sorted(set(peaks))[:2])
    if size>=81:
        changes=[100*(c[i]/c[i-1]-1) for i in range(-80,0)]
        base=statistics.pstdev(changes[:-20])
        if base:
            data['contraction']=statistics.pstdev(changes[-20:])/base
    for n in (60,120,250,500,750):
        if size>=n:
            data['rank'+str(n)]=100*(sum(x<price for x in c[-n:])+.5*c[-n:].count(price))/n
    for n in (20,60):
        if size>n:
            data['start'+str(n)]=dates[-n-1]
            data['ret'+str(n)]=100*(price/c[-n-1]-1)
    return {k:round(x,4) if isinstance(x,float) else x for k,x in data.items()}


def market_context(source,day):
    sym='sh000300'
    data=history(source.fetch(QUOTE.format(sym,150)),sym)
    prices={r[0]:float(r[2]) for r in data}
    if (len(prices)<61 or len(prices)!=len(data) or list(prices)!=sorted(prices)
            or data[-1][0]!=day or not all(math.isfinite(x) and x>0 for x in prices.values())):
        raise ValueError('基准日期或价格异常')
    return prices


def enrich(source,result,previous,prices=None):
    from quant_market import now
    day=result['date']
    rows=result['rows']
    prior={r['code']:r for r in (previous or {}).get('rows',[])}
    labels={}
    for code,r in prior.items():
        if r.get('industry') or r.get('themes'):
            labels[code]={k:r[k] for k in ('industry','themes','boardDate') if k in r}
    try:
        prices=prices or market_context(source,day)
        closes=list(prices.values())
        trend=sum(prices[day]>=statistics.mean(closes[-n:]) for n in (20,60))
    except Exception as exc:
        print('沪深300暂缺',type(exc).__name__)
        prices={}
    for row in rows:
        code=row['code']
        if not row.get('research'):
            # Upgrade already published rows only when the same close is available.
            try:
                _,bars=source.quote(code,day,local_only=True)
                if (bars[-1][0]==day and
                        [x[3] for x in bars[-60:]]==row['closes'] and
                        [x[4] for x in bars[-60:]]==row['volumes']):
                    row['research']=research(bars)
            except Exception:
                continue
        x=row.get('research')
        if x and prices:
            x['market']=trend
            for n in ('20','60'):
                start=x.get('start'+n)
                if start in prices:
                    x['excess'+n]=round(x['ret'+n]-100*(prices[day]/prices[start]-1),4)
        elif x:
            old=prior.get(code,{}).get('research',{})
            if all(x.get(k)==old.get(k) for k in ('start20','start60','ret20','ret60')):
                x.update({k:old[k] for k in ('market','excess20','excess60') if k in old})
    missing=sorted(r['code'] for r in rows if not labels.get(r['code'],{}).get('industry'))
    from concurrent.futures import ThreadPoolExecutor
    def query(batch):
        try:
            return boards(source,batch)
        except Exception as exc:
            print('板块待补',batch[0],type(exc).__name__)
            return {}
    batches=[missing[i:i+25] for i in range(0,len(missing),25)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for items in pool.map(query,batches):
            stamp=now().date().isoformat()
            for k,v in items.items():
                if v.get('industry') or k not in labels:
                    labels[k]=dict(v,boardDate=stamp)
    for row in rows:
        row.update(labels.get(row['code'],{}))
    print('候选',len(rows),'行业',sum(bool(r.get('industry')) for r in rows),
          '概念',sum(bool(r.get('themes')) for r in rows),
          '扩展指标',sum(bool(r.get('research')) for r in rows),
          '强弱对比',sum('excess60' in r.get('research',{}) for r in rows))
