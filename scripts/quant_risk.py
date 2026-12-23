"""Reported financial trends are independent of eligibility and price scores."""
from datetime import date,timedelta
import math
from urllib.parse import urlencode
from quant_info import REPORT
from quant_signals import clean

FIELDS={'INCOME':'PARENT_NETPROFIT,TOTAL_OPERATE_INCOME,INDUSTRY_NAME',
        'CASHFLOW':'NETCASH_OPERATE','BALANCE':'DEBT_ASSET_RATIO,MONETARYFUNDS,SHORT_LOAN'}


def load_reports(source,codes,day,kind):
    items=','.join('"'+k+'"' for k in codes)
    start=(date.fromisoformat(day)-timedelta(days=1000)).isoformat()
    args=dict(reportName='RPT_DMSK_FN_'+kind,columns='SECURITY_CODE,REPORT_DATE,NOTICE_DATE,'+FIELDS[kind],
              filter=f"(SECURITY_CODE in ({items}))(REPORT_DATE>='{start}')(NOTICE_DATE<='{day}')",
              pageSize=500,sortColumns='REPORT_DATE',sortTypes='-1')
    out=source.fetch(REPORT+urlencode(args))['result']
    if int(out['pages'])!=1 or int(out['count'])!=len(out['data']):
        raise ValueError('财报返回不完整')
    return out['data']


def trend(records,day,period):
    # Reports are year-to-date. Difference only adjacent periods of the same year.
    data={}
    for r in records:
        if not r.get('NOTICE_DATE') or not r.get('REPORT_DATE'):
            continue
        d=r['REPORT_DATE'][:10]
        if not d<=r['NOTICE_DATE'][:10]<=day or d>period:
            continue
        dt=date.fromisoformat(d)
        key=dt.year*4+dt.month//3-1
        data.setdefault(key,{}).update(r)
    dt=date.fromisoformat(period)
    end=dt.year*4+dt.month//3-1
    def val(i,k):
        a=data.get(i,{}).get(k)
        if isinstance(a,(int,float)) and math.isfinite(a):
            return a
    def quarter(i,k):
        a=val(i,k)
        b=val(i-1,k) if i%4 else 0
        return a-b if None not in (a,b) else None
    def rolling(v):
        return sum(v[:4])/1e8 if None not in v[:4] else None
    p,rev,cf=[[quarter(end-j,k) for j in range(7)] for k in
              ('PARENT_NETPROFIT','TOTAL_OPERATE_INCOME','NETCASH_OPERATE')]
    debt=val(end,'DEBT_ASSET_RATIO')
    cash,loan=val(end,'MONETARYFUNDS'),val(end,'SHORT_LOAN')
    industry=(data.get(end,{}).get('INDUSTRY_NAME') or '').rstrip('ⅠⅡⅢ')
    financial=any(a in industry for a in ('银行','证券','保险','金融','信托'))
    tags=[]
    complete=None not in (p[0],p[4],rev[0],rev[4],cf[0],cf[4],rolling(cf),rolling(p),debt)
    flag=0
    if p[0] is not None and p[0]<0:
        flag=1
        if None not in p[:4] and max(p[:4])<0:
            tags.append('连续四季亏损')
        else:
            tags.append('单季亏损')
        if p[4] is not None and p[0]<p[4]<0:
            tags.append('同比亏损扩大')
            flag=2
        if None not in (p[0],p[1],p[4],p[5]) and p[4]<p[0]<0 and p[5]<p[1]<0:
            tags.append('连续同比减亏')
    if None not in (p[0],p[4]) and p[4]<0<p[0]:
        tags.append('同比扭亏')
    if None not in (cf[0],cf[4]) and cf[0]>cf[4]:
        tags.append('经营现金流同比改善')
    if None not in (rev[0],rev[4]) and rev[0]>rev[4]:
        tags.append('营收同比增长')
    if not financial and rolling(cf) is not None and rolling(cf)<0:
        tags.append('近四季经营现金流为负')
        flag=max(flag,1)
    if not financial and debt is not None and debt>=80:
        tags.append('高负债率')
        flag=max(flag,1)
        if None not in (cash,loan) and loan>cash:
            tags.append('货币资金低于短期借款')
            flag=2
    return clean(dict(tags=tags,risk='高' if flag==2 else '待核验' if not complete or financial else '中' if flag else '低',
                group=industry,profit=rolling(p),cash=rolling(cf),debt=debt,
                quarter=p[0]/1e8 if p[0] is not None else None,complete=complete))


def reports(source,rows,previous,day):
    old={r['code']:r for r in (previous or {}).get('rows',[])}
    pending=[]
    for r in rows:
        prior=old.get(r['code'],{})
        if prior.get('finance') and prior.get('period')==r['period'] and prior.get('notice')==r.get('notice'):
            r['finance']=prior['finance']
        if not r.get('finance',{}).get('complete'):
            pending.append(r)
    from concurrent.futures import ThreadPoolExecutor
    def read(pair):
        batch,kind=pair
        try:
            return load_reports(source,batch,day,kind)
        except Exception as exc:
            print('财务趋势缺项',kind,type(exc).__name__)
            return []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(0,len(pending),40):
            batch=pending[i:i+40]
            bycode={r['code']:[] for r in batch}
            for results in pool.map(read,[(list(bycode),k) for k in FIELDS]):
                for item in results:
                    if item.get('SECURITY_CODE') in bycode:
                        bycode[item['SECURITY_CODE']].append(item)
            for r in batch:
                try:
                    f=trend(bycode[r['code']],day,r['period'])
                    if f['complete'] or not r.get('finance'):
                        r['finance']=f
                except (KeyError,TypeError,ValueError):
                    continue
