"""Maintain per-security evidence separately from complete exchange-wide pools."""
from datetime import date,datetime
import json
import math
from pathlib import Path
from quant_market import CN, main_board, risk_name, symbol


def verified_up(day,path):
    try:
        obj=json.loads(path.read_text())
        pool=obj['data']
        table={a['code']:a for a in pool}
        if (obj.get('date')==day and obj.get('kind')=='up' and obj.get('source')
                and 0<len(table)==len(pool)==obj['count']
                and all(main_board(k) and type(v['streak']) is int and v['streak']>0
                        for k,v in table.items())):
            return table
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        pass
    return None


def hints(raw,day):
    # Secondary records are positive leads only. An empty response proves nothing.
    codes=[]
    for r in raw:
        stamp=datetime.fromtimestamp(int(r['limit_time']),CN)
        if stamp.date().isoformat()!=day:
            raise ValueError('事件日期不符')
        k=r['code']
        if main_board(k) and not risk_name(r['name'],k):
            codes.append(k)
    if len(codes)!=len(set(codes)):
        raise ValueError('重复事件')
    return sorted(codes)


def price_mark(q,code,day):
    try:
        if (q[2]!=code or risk_name(q[1],code) or not main_board(code)
                or datetime.strptime(q[30][:14],'%Y%m%d%H%M%S').date().isoformat()!=day
                or q[30][8:14]<'150000'):
            return
        prev,o,c,hi,lo,v,v2,upper,lower=[float(q[i]) for i in (4,5,3,33,34,6,36,47,48)]
        if (not all(math.isfinite(x) and x>0 for x in (prev,o,c,hi,lo,v,v2,upper,lower))
                or abs(v-v2)>2 or not lower<=lo<=min(o,c)<=max(o,c)<=hi<=upper
                or not lower<prev<upper):
            return
        return [prev,o,c,upper,lower]
    except (IndexError,KeyError,ValueError,TypeError):
        return


def capture(source,names,day):
    marks={}
    for code in names:
        q=source.closes.get(symbol(code))
        mark=price_mark(q,code,day) if q else None
        if mark:
            marks[code]=mark
    return dict(date=day,marks=marks)


def load_marks(path,day):
    try:
        obj=json.loads(path.read_text())
        if obj['date']==day and date.fromisoformat(day).isoformat()==day:
            return {k:v for k,v in obj['marks'].items() if main_board(k) and len(v)==5 and
                    all(math.isfinite(z) and z>0 for z in v) and v[4]<v[0]<v[3]
                    and v[4]<=min(v[1:3])<=max(v[1:3])<=v[3]}
    except (OSError,KeyError,TypeError,ValueError,AttributeError):
        pass
    return {}
