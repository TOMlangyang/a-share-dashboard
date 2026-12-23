"""Prefer full official main board lists. Do not count obsolete search aliases as active."""
from datetime import date
from io import BytesIO
import json
from pathlib import Path
from urllib.request import urlopen,Request
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from quant_market import main_board,universe,LIST,risk_name

SH='https://query.sse.com.cn/sseQuery/commonQuery.do?STOCK_TYPE=1&REG_PROVINCE=&CSRC_CODE=&STOCK_CODE=&sqlId=COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L&COMPANY_STATUS=2%2C4%2C5%2C7%2C8&type=inParams&isPagination=true&pageHelp.cacheSize=1&pageHelp.beginPage=1&pageHelp.pageSize=10000&pageHelp.pageNo=1&pageHelp.endPage=1'
SZ='https://www.szse.cn/api/report/ShowReport?SHOWTYPE=xlsx&CATALOGID=1110&TABKEY=tab1'
BASE=Path('scripts/quant_roster.json')


def shanghai(raw):
    data=json.loads(raw)
    rows=data['result']
    if len(rows)!=int(data['pageHelp']['total']):
        raise ValueError('沪市分页不完整')
    return [(r['A_STOCK_CODE'],r['SEC_NAME_CN']) for r in rows if r['STOCK_TYPE']=='1' and r['DELIST_DATE']=='-']


def shenzhen(raw):
    with ZipFile(BytesIO(raw)) as z:
        path='xl/worksheets/sheet1.xml'
        if z.getinfo(path).file_size>32*1024*1024:
            raise ValueError('深市文件过大')
        sheet=ET.fromstring(z.read(path))
    out=[]
    for i,row in enumerate(sheet.iterfind('.//{*}row')):
        fields={c.attrib['r'].rstrip('0123456789'):c.findtext('{*}is/{*}t','') for c in row.findall('{*}c')}
        values=tuple(fields.get(k) for k in 'AEF')
        if i==0 and values!=('板块','A股代码','A股简称'):
            raise ValueError('深市列变更')
        if values[0]=='主板' and values[1]:
            out.append(values[1:])
    return out


def checked(rows,prefix,previous=None):
    table=dict(rows)
    if (len(table)!=len(rows) or len(table)<1200 or
            any(not k.startswith(prefix) or not main_board(k) or not v.strip() for k,v in rows)):
        raise ValueError('交易所名单不完整')
    if previous and (len(previous.keys()-table.keys())>10 or len(table.keys()-previous.keys())>50):
        raise ValueError('交易所名单变动异常')
    return table


def current(source,clock):
    baseline=json.loads(BASE.read_text())
    age=(clock.date()-date.fromisoformat(baseline['date'])).days
    names={}
    origins={}
    fallback=None
    for prefix,url,parse in [('6',SH,shanghai),('0',SZ,shenzhen)]:
        prior=checked(list(baseline[prefix].items()),prefix)
        try:
            headers={'Referer':'https://www.sse.com.cn/assortment/stock/list/share/','User-Agent':'Mozilla/5.0'} if prefix=='6' else {'User-Agent':'Mozilla/5.0'}
            with urlopen(Request(url,headers=headers),timeout=15) as resp:
                raw=resp.read(8*1024*1024)
            table=checked(parse(raw),prefix,prior if 0<=age<=30 else None)
            origins[prefix]='交易所'
        except Exception as e:
            print('名单读取异常',prefix,type(e).__name__)
            if 0<=age<=7:
                table=prior
                origins[prefix]=baseline['date']+' 交易所备份'
            else:
                if fallback is None:
                    fallback=universe(source.fetch(LIST))
                table={k:v for k,v in fallback.items() if k.startswith(prefix)}
                origins[prefix]='巨潮检索表，含待确认代码'
        names.update(table)
        print('主板名单',prefix,origins[prefix],len(table),'普通股',sum(not risk_name(v,k) for k,v in table.items()))
    return names,origins
