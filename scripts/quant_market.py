"""只读公开接口。按交易日缓存，禁止用过期日线代替当天数据。"""
import gzip
import json
import math
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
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
    if len(bars)<750:
        raise Skip('有效日线不足750根')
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


class Market:
    def __init__(self, root, gap, refresh=False):
        self.refresh=refresh
        self.root = Path(root)
        self.gap = gap
        self.lock = threading.Lock()
        self.next = 0
        self.blocked = False

    def fetch(self, url):
        for attempt in range(3):
            with self.lock:
                if self.blocked:
                    raise RuntimeError('服务限流，已停止后续网络请求')
                time.sleep(max(0,self.next-time.monotonic()))
                self.next=time.monotonic()+self.gap
            try:
                req=Request(url,headers={'User-Agent':'Mozilla/5.0'})
                with urlopen(req,timeout=15) as f:
                    return json.loads(f.read().decode('utf-8-sig'))
            except (OSError, ValueError) as exc:
                if isinstance(exc,HTTPError) and exc.code in (403,429):
                    self.blocked=True
                    raise RuntimeError('接口拒绝访问或限流，请稍后重试') from exc
                if attempt==2:
                    raise
                time.sleep(2**attempt)

    def quote(self,code,day):
        sym=('sh' if code.startswith('6') else 'sz')+code
        # Match overlap including pre-adjusted OHLC. On a corporate action,
        # changed adjustment basis or a gap, download the full window.
        p=self.root/'quotes'/(code+'.json.gz')
        old=None
        if p.exists():
            try:
                old=json.loads(gzip.decompress(p.read_bytes()))
                if not self.refresh and history(old, sym)[-1][0]==day:
                    return parse_quote(old,sym,day)
            except (OSError,ValueError,KeyError,TypeError,EOFError,IndexError):
                old=None
        merged=None
        if old:
            tail=self.fetch(QUOTE.format(sym,30))
            merged=merge_quotes(old,tail,sym)
        obj=merged or self.fetch(QUOTE.format(sym,800))
        result=parse_quote(obj,sym,day)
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
    if not after or len(before)<750 or before[-1][0]>after[-1][0]:
        return None
    overlap=[r for r in after if r[0]<=before[-1][0]]
    if len(overlap)<5 or [r[:6] for r in before[-len(overlap):]]!=[r[:6] for r in overlap]:
        return None
    tail['data'][sym]['qfqday']=(before[:-len(overlap)]+after)[-800:]
    return tail
