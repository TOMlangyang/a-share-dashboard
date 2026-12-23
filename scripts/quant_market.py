"""只读公开接口。按交易日缓存，禁止用过期日线代替当天数据。"""
import gzip
import json
import math
import threading
from urllib.parse import urlsplit
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.client import HTTPException
import unicodedata
from update_data import eligible, VALID_PREFIXES


def main_board(code):
    return len(code)==6 and code.isascii() and code.isdigit() and code.startswith(VALID_PREFIXES)


def risk_name(name,code):
    n = ''.join(unicodedata.normalize('NFKC', name or '').upper().split())
    return not n or '退' in n or not eligible(code, n)


CN = timezone(timedelta(hours=8))
LIST = 'https://www.cninfo.com.cn/new/data/szse_stock.json'
QUOTE = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={},day,,,{},qfq'
BAL = ('https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_F10_FINANCE_GBALANCE'
       '&columns=ALL&filter=%28SECURITY_CODE%3D%22{}%22%29&pageSize=2&sortColumns=REPORT_DATE&sortTypes=-1')


class Skip(Exception):
    """明确不属于候选的证券。"""


def now():
    return datetime.now(CN)


def universe(payload):
    result = {x['code']:x['zwjc'] for x in payload['stockList']
              if x['category']=='A股' and main_board(x['code'])}
    if min(sum(k.startswith(prefix) for k in result) for prefix in ('00','60')) < 800:
        raise ValueError('主板名单不完整，请检查巨潮资讯返回值')
    return result


def trade_day(payload, clock):
    obj = payload['data']['sh000001']
    latest = (obj.get('day') or obj['qfqday'])[-1][0]
    d = date.fromisoformat(latest)
    if d>clock.date() or (clock.date()-d).days>14:
        raise ValueError('指数行情日期异常，请检查时钟或行情接口')
    if d == clock.date() and clock.strftime('%H:%M')<'15:01':
        raise ValueError('尚未收盘或数据未更新，请在北京时间15:01以后运行')
    return latest


def parse_quote(payload, sym, asof):
    data = payload['data'][sym]
    qt = data['qt'][sym]
    if qt[2]!=sym[2:]:
        raise ValueError('股票代码不符')
    name = ''.join(qt[1].split())
    if risk_name(name,sym[2:]):
        raise Skip('风险警示或退市')
    rows = data.get('qfqday') or data.get('day')
    if not rows:
        raise ValueError('日线为空')
    if rows[-1][0]!=asof or qt[30][:8]!=asof.replace('-',''):
        raise ValueError('行情日期不符，可能停牌或数据未更新')
    stamp=str(qt[30])
    if len(stamp)<14 or not stamp[:14].isdigit() or stamp[8:14]<'150000':
        raise ValueError('行情仍为盘中快照')
    if not all(math.isfinite(float(qt[j])) for j in (3,6)):
        raise ValueError('收盘行情异常')
    if abs(float(rows[-1][5])-float(qt[6]))>max(2,float(qt[6])*.0001):
        raise ValueError('成交量尚未同步')
    if float(qt[6])<=0:
        raise Skip('无成交')
    # 腾讯成交量单位手，快照流通股本单位股，换手为近似值。
    shares = float(qt[72]) if len(qt)>72 and qt[72] else 0
    bars = []
    for row in rows:
        dt,_,close,high,low,vol = row[:6]
        vol = float(vol)
        if vol>0:
            bars.append((dt,float(high),float(low),float(close),vol,
                         vol*10000/shares if shares>0 else None))
    if not bars or bars[-1][0]!=asof or abs(bars[-1][3]-float(qt[3]))>.011:
        raise ValueError('收盘价或末日成交信息不符')
    if len(qt)>38 and qt[38] and shares>0:
        if abs(float(qt[38])-bars[-1][-1])>max(.06,.1*float(qt[38])):
            bars=[(*b[:-1],None) for b in bars]
    return name,bars


def parse_equity(payload, code, asof):
    rows = payload['result']['data']
    known = [x for x in rows if x['SECURITY_CODE']==code and x.get('NOTICE_DATE')
             and x['REPORT_DATE'][:10]<=x['NOTICE_DATE'][:10]<=asof]
    if not known:
        raise ValueError('无截至当日已公告的财报')
    x = max(known,key=lambda r:r['REPORT_DATE'])
    if risk_name(x['SECURITY_NAME_ABBR'],code):
        raise Skip('财报名称风险警示或退市')
    value=float(x['TOTAL_PARENT_EQUITY'])
    if not math.isfinite(value) or (date.fromisoformat(asof)-date.fromisoformat(x['REPORT_DATE'][:10])).days>250:
        raise ValueError('归母净资产无效或财报过旧')
    return value,x['REPORT_DATE'][:10],x['NOTICE_DATE'][:10]


SINA_DAILY=('https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData'
            '?symbol={}&scale=240&ma=no&datalen=1250')
SINA_FACTORS='https://finance.sina.com.cn/realstock/company/{}/qfq.js'


def decode_factors(raw,sym):
    # Extract JSON only. Never execute the provider's JavaScript.
    prefix='var '+sym+'qfq='
    text=raw.decode('utf-8-sig').strip()
    if not text.startswith(prefix):
        raise ValueError('复权因子代码异常')
    return json.JSONDecoder().raw_decode(text[len(prefix):].lstrip())[0]


def adjusted_rows(day,daily,adjustment):
    factors=adjustment['data']
    if not factors or int(adjustment['total'])!=len(factors) or not daily or daily[-1]['day']!=day:
        raise ValueError('日线缺失或因子数量异常')
    series=[(date.fromisoformat(x['d']).isoformat(),float(x['f'])) for x in factors]
    if (series[0][0]>day or series[0][1]!=1 or any(not math.isfinite(f) or f<=0 for d,f in series)
            or any(a[0]<=b[0] for a,b in zip(series,series[1:]))):
        raise ValueError('备用复权因子异常')
    bars=[]
    for row in daily:
        dt=date.fromisoformat(row['day']).isoformat()
        factor=next((f for d,f in series if d<=dt),None)
        if not factor or (bars and dt<=bars[-1][0]):
            raise ValueError('备用日线顺序或因子覆盖异常')
        o,c,h,l=[round(float(row[k])/factor,3) for k in ('open','close','high','low')]
        vol=float(row['volume'])/100
        if not math.isfinite(vol) or vol<0 or (vol and not 0<l<=min(o,c)<=max(o,c)<=h):
            raise ValueError('备用量价异常')
        bars.append([dt,o,c,h,l,vol])
    return bars


def alternate_history(sym,day,qt,daily,adjustment):
    factors=adjustment['data']
    if (not factors or int(adjustment['total'])!=len(factors)
            or not daily or daily[-1]['day']!=day or qt[2]!=sym[2:]
            or qt[30][:8]!=day.replace('-','') or qt[30][8:14]<'150000'):
        raise ValueError('备用日线日期、代码或复权资料异常')
    bars=adjusted_rows(day,daily,adjustment)
    if (any(abs(bars[-1][i]-float(qt[j]))>.001 for i,j in ((2,3),(3,33),(4,34)))
            or abs(bars[-1][5]-float(qt[6]))>2):
        raise ValueError('备用日线与收盘快照不符')
    return {'provider':'sina','data':{sym:{'qfqday':bars,'qt':{sym:qt}}}}


class Market:
    def __init__(self, root, gap, refresh=False):
        self.refresh=refresh
        self.root = Path(root)
        self.gap = gap
        self.lock = threading.Lock()
        self.next = {}
        self.blocked = set()
        self.closes = {}
        self.prev_date = None
        self.providers = {}
        self.primary_errors = 0

    def fetch(self, url):
        host=urlsplit(url).hostname
        for attempt in range(2):
            with self.lock:
                if host in self.blocked:
                    raise RuntimeError('服务限流，已停止后续网络请求')
                time.sleep(max(0,self.next.get(host,0)-time.monotonic()))
                self.next[host]=time.monotonic()+self.gap
            try:
                req=Request(url,headers={'User-Agent':'Mozilla/5.0'})
                with urlopen(req,timeout=15) as f:
                    raw=f.read()
                    if host=='qt.gtimg.cn':
                        return parse_batch(raw.decode('gb18030'))
                    if host=='finance.sina.com.cn':
                        return decode_factors(raw,urlsplit(url).path.split('/')[-2])
                    return json.loads(raw.decode('utf-8-sig'))
            except HTTPException as exc:
                # IncompleteRead may contain truncated JSON. Never parse partial payloads.
                if attempt==1:
                    raise OSError('服务器传输中断') from exc
                time.sleep(1)
            except (OSError, ValueError) as exc:
                if isinstance(exc,HTTPError) and exc.code in (403,429):
                    self.blocked.add(host)
                    raise RuntimeError('接口拒绝访问或限流，请稍后重试') from exc
                if isinstance(exc,HTTPError) and exc.code==501:
                    raise
                if attempt==1:
                    raise
                time.sleep(2**attempt)

    def load_closes(self,codes):
        symbols=[symbol(k) for k in codes]
        self.closes.update(self.fetch("https://qt.gtimg.cn/q="+','.join(symbols)))

    def download(self,code,day,old):
        sym=symbol(code)
        if (self.primary_errors<2 or time.monotonic()>=getattr(self,"retry_after",0)) and 'web.ifzq.gtimg.cn' not in self.blocked:
            try:
                merged=None
                if old and old.get('provider')!='sina':
                    tail=self.fetch(QUOTE.format(sym,30))
                    merged=merge_quotes(old,tail,sym)
                obj=merged or self.fetch(QUOTE.format(sym,800))
                parse_quote(obj,sym,day)
                self.primary_errors=0
                return obj
            except (OSError,RuntimeError,KeyError,TypeError,IndexError,ValueError) as exc:
                self.primary_errors+=1
                self.retry_after=time.monotonic()+90
                print('主日线服务异常',type(exc).__name__,getattr(exc,'code',''))
        if sym not in self.closes:
            self.load_closes([code])
        qt=self.closes[sym]
        if qt[30][:8]!=day.replace('-','') or qt[30][8:14]<'150000':
            raise ValueError('收盘未同步或停牌')
        daily=self.fetch(SINA_DAILY.format(sym))
        if not daily or daily[-1]['day'] not in (day,self.prev_date):
            raise ValueError('历史日线未同步')
        factors=self.fetch(SINA_FACTORS.format(sym))
        if daily[-1]['day']==self.prev_date:
            # A lagging feed may only be bridged by one verified, ex-rights-free session.
            cached={'provider':'sina','data':{sym:{'qfqday':adjusted_rows(self.prev_date,daily,factors)}}}
            merged=append_close(cached,sym,qt,self.prev_date,day)
            if not merged:
                raise ValueError('备用历史与昨收不一致')
            return merged
        return alternate_history(sym,day,qt,daily,factors)

    def quote(self,code,day,local_only=False):
        sym=('sh' if code.startswith('6') else 'sz')+code
        # Match overlap including pre-adjusted OHLC. On a corporate action,
        # changed adjustment basis or a gap, download the full window.
        p=self.root/'quotes'/(code+'.json.gz')
        old=None
        if p.exists():
            try:
                old=json.loads(gzip.decompress(p.read_bytes()))
                if not self.refresh and history(old, sym)[-1][0]==day:
                    self.providers[code]=old.get('provider','tencent')
                    return parse_quote(old,sym,day)
            except (OSError,ValueError,KeyError,TypeError,EOFError,IndexError):
                old=None
        merged=None
        if old and sym in self.closes:
            merged=append_close(old,sym,self.closes[sym],self.prev_date,day)
        if local_only and not merged:
            raise LookupError('需回补历史')
        obj=merged or self.download(code,day,old)
        self.providers[code]=obj.get('provider','tencent')
        # Cache short histories too, so new listings need not be downloaded daily.
        result=parse_quote(obj,sym,day)
        self.closes[sym]=obj["data"][sym]["qt"][sym]
        p.parent.mkdir(exist_ok=True,parents=True)
        tmp=p.with_suffix('.tmp')
        tmp.write_bytes(gzip.compress(json.dumps(obj).encode(),compresslevel=2))
        tmp.replace(p)
        return result

    def equity(self,code,day):
        return parse_equity(self.fetch(BAL.format(code)),code,day)


def history(obj,sym):
    stock=obj['data'][sym]
    return stock.get('qfqday') or stock['day']


def merge_quotes(old,tail,sym):
    before,after=history(old,sym),history(tail,sym)
    if not after or not before or before[-1][0]>after[-1][0]:
        return None
    overlap=[r for r in after if r[0]<=before[-1][0]]
    if len(overlap)<5 or [r[:6] for r in before[-len(overlap):]]!=[r[:6] for r in overlap]:
        return None
    tail['data'][sym]['qfqday']=(before[:-len(overlap)]+after)[-1250:]
    return tail


def symbol(code):
    return ('sh' if code.startswith('6') else 'sz')+code


def parse_batch(raw):
    result={}
    for line in raw.splitlines():
        key,sep,body=line.strip().partition('="')
        if sep and key.startswith('v_') and body.endswith('";'):
            qt=body[:-2].split('~')
            if len(qt)>72 and key[2:]==symbol(qt[2]):
                result[key[2:]]=qt
    if not result:
        raise ValueError('收盘批次无可用股票')
    return result


def append_close(old,sym,qt,previous,day):
    """Append a confirmed next-session bar only on the same adjustment basis."""
    try:
        rows=history(old,sym)
        if rows and rows[-1][0]==day:
            rows=rows[:-1]
        last=rows[-1]
        if (last[0]!=previous or previous>=day or qt[2]!=sym[2:]
                or qt[30][:8]!=day.replace('-','') or qt[30][8:14]<'150000'
                or qt[1].strip().upper().startswith(('XR','XD','DR'))
                or abs(float(last[2])-float(qt[4]))>.001
                or abs(float(qt[6])-float(qt[36]))>2):
            return None
        if not 0<float(qt[34])<=float(qt[3])<=float(qt[33]) or float(qt[6])<=0:
            return None
        new=[day,qt[5],qt[3],qt[33],qt[34],qt[6]]
        return {'provider':old.get('provider','tencent'),'data':{sym:{'qfqday':(rows+[new])[-1250:],'qt':{sym:qt}}}}
    except (IndexError,TypeError,KeyError,ValueError):
        return None


def finance_url(codes,day,kind):
    if not 1<=len(codes)<=40 or not all(main_board(k) for k in codes):
        raise ValueError('非法财报批次')
    start=(date.fromisoformat(day)-timedelta(days=250)).isoformat()
    items=','.join('%22'+k+'%22' for k in codes)
    return ('https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_F10_FINANCE_'
            +kind+'BALANCE&columns=SECURITY_CODE,SECURITY_NAME_ABBR,REPORT_DATE,NOTICE_DATE,TOTAL_PARENT_EQUITY'
            '&filter=%28SECURITY_CODE%20in%20%28'+items+'%29%29%28REPORT_DATE%3E%3D%27'+start+
            '%27%29&pageSize=300&sortColumns=REPORT_DATE&sortTypes=-1')


def batch_equity(source,codes,day):
    """Only use records for the requested securities and disclosed report dates."""
    found={}
    for kind in ('G','B','S','I'):
        todo=[k for k in codes if k not in found]
        if not todo:
            break
        try:
            data=source.fetch(finance_url(todo,day,kind))
            result=data.get('result') or {}
            if int(result.get('pages') or 0)>1:
                raise ValueError('财报返回多页')
            rows=result.get('data') or []
            for k in todo:
                if any(r.get('SECURITY_CODE')==k for r in rows):
                    found[k]=data
        except (OSError,RuntimeError,ValueError,TypeError) as exc:
            print('财报批次',kind,type(exc).__name__,str(exc)[:90])
    return found
