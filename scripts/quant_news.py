"""公告只作为核查线索。依据公告日、可见时间和证券代码，禁止提取未来公告。"""
import re
from http.client import HTTPException
from datetime import datetime
from quant_market import CN,main_board

URL=('https://np-anotice-stock.eastmoney.com/api/security/ann?sr=-1&page_size=100'
     '&page_index={}&ann_type=A&begin_time={}&end_time={}')
RISK=r'立案|行政处罚|违规担保|重大诉讼|退市风险|债务逾期|被实施风险警示|终止上市'
EVENT=r'中标|重大合同|签订.*合同|获得.*批准|药品注册|投产|产能|价格调整|业绩预告|业绩快报|投资建设|重组|增持|减持|回购|股权激励|收购|订单|战略合作|终止|澄清|风险提示'


def parse(items,day,clock):
    for a in items:
        title=a.get('title','').strip()
        ref=a.get('art_code','')
        stamp=max(str(a.get('display_time',''))[:19],str(a.get('eiTime',''))[:19])
        if (not re.fullmatch('AN[0-9]{12,28}',ref) or str(a.get('notice_date',''))[:10]!=day
                or len(stamp)!=19 or stamp[:10]>day):
            continue
        try:
            if datetime.strptime(stamp,'%Y-%m-%d %H:%M:%S').replace(tzinfo=CN)>clock:
                continue
        except ValueError:
            continue
        risk=bool(re.search(RISK,title))
        if not (risk or re.search(EVENT,title)):
            continue
        for item in a.get('codes',[]):
            k=item.get('stock_code','')
            if main_board(k):
                yield k,dict(title=title[:160],ref=ref,time=stamp,risk=risk)


def add_news(source,result,clock,previous=None):
    day=result['date']
    seen={}
    for r in (previous or {}).get('rows',[]):
        if previous.get('date')==day:
            for a in r.get('news',[]):
                seen.setdefault(r['code'],{})[a['ref']]=a
    count=0
    done=False
    total=None
    try:
        for i in range(1,21):
            data=source.fetch(URL.format(i,day,day))['data']
            total=int(data['total_hits'])
            items=data['list']
            for code,item in parse(items,day,clock):
                seen.setdefault(code,{})[item['ref']]=item
            count+=len(items)
            if count>=total:
                done=True
                break
            if not items:
                break
    except (HTTPException,OSError,ValueError,RuntimeError,KeyError,TypeError,AttributeError,IndexError,OverflowError) as e:
        print('公告待补',type(e).__name__)
    for row in result['rows']:
        if row['code'] in seen:
            row['news']=sorted(seen[row['code']].values(),key=lambda a:(a['risk'],a['time']),reverse=True)[:4]
    result['announcements']=dict(read=count,total=total,complete=done)
