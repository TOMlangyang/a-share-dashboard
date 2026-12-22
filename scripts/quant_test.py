import json
import subprocess
import unittest
from datetime import date, timedelta
from quant import inspect, features, validate
from quant_market import parse_equity, merge_quotes, history, main_board, risk_name


def fixture(prices=(),volume=()):
    c=[10.]*800
    c[180]=23
    c[665]=9.6
    v=[100.]*765+[35.]*35
    if prices:
        c[-len(prices):]=prices
    if volume:
        v[-len(volume):]=volume
    return [((date(2025,12,31)-timedelta(days=(799-i)*2)).isoformat(),p+.1,p-.1,p,v[i],1.3) for i,p in enumerate(c)]


def signals(f,**params):
    src="""const {evaluate,defaults}=require('./data/quant/model.js');
    const [f,p]=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(Object.keys(evaluate(f,{...defaults,...p})).join(''))"""
    return subprocess.check_output(['node','-e',src],input=json.dumps([f,params]),text=True).strip()


class QuantTest(unittest.TestCase):
    def test_close_guard(self):
        from datetime import datetime
        from quant_market import trade_day, parse_quote
        day='2025-12-31'
        data={'data':{'sh000001':{'day':[[day]]}}}
        with self.assertRaises(ValueError):
            trade_day(data,datetime(2025,12,31,14,59))
        self.assertEqual(trade_day(data,datetime(2025,12,31,15,1)),day)
        qt=['']*80
        qt[1],qt[2],qt[3],qt[6],qt[30]='示例','600001','10','35','20251231145959'
        bars=[[d,cl,cl,h,l,v] for d,h,l,cl,v,t in fixture()]
        payload={'data':{'sh600001':{'qt':{'sh600001':qt},'qfqday':bars}}}
        with self.assertRaises(ValueError):
            parse_quote(payload,'sh600001',day)
        qt[30]='20251231150002'
        self.assertEqual(parse_quote(payload,'sh600001',day)[0],'示例')
        qt[6]='100'
        with self.assertRaises(ValueError):
            parse_quote(payload,'sh600001',day)

    def test_repair(self):
        from quant import retry_missing
        from unittest.mock import patch
        snap=dict(stats={'通过':1,'行情待核验':2},checked=['600001'],rows=[{'code':'600001'}],
                  unknown=[dict(code=k,stage='行情待核验') for k in ['600002','600003']])
        with patch('quant.inspect',return_value=('通过',dict(code='600002'))) as check:
            r=retry_missing(snap,None,'2025-12-31',{'600002':'示例'})
            self.assertEqual(check.call_count,1)
            self.assertEqual(r['checked'],['600001','600002'])
            self.assertEqual(r['stats']['行情待核验'],1)
            self.assertEqual(r['unknown'][0]['code'],'600003')
            self.assertIsNone(retry_missing(r,None,'2025-12-31',{}))

    def test_scope(self):
        self.assertTrue(all(main_board(c) for c in ['600000','000002','003001','605001']))
        self.assertFalse(any(main_board(c) for c in ['300000','688123','920001','60001']))
        self.assertTrue(all(risk_name(n,"600000") for n in ['*ST示例','退市示例','ＳＴ模拟']))
        record=dict(SECURITY_CODE='000002',SECURITY_NAME_ABBR='模拟亏损',TOTAL_PARENT_EQUITY=5,
                    REPORT_DATE='2025-09-30',NOTICE_DATE='2025-10-31',PE=-1,NET_PROFIT=-5)
        later=dict(record,NOTICE_DATE='2026-01-10',REPORT_DATE='2025-12-31',TOTAL_PARENT_EQUITY=-1)
        self.assertEqual(parse_equity({'result':{'data':[later,record]}},'000002','2025-12-31')[0],5)

    def test_models(self):
        self.assertEqual(signals(features(fixture())),'A')
        self.assertEqual(signals(features(fixture([10.5],[70]))),'AB')
        self.assertEqual(signals(features(fixture([10.5],[69]))),'A')
        self.assertEqual(signals(features(fixture([10.5],[69])),mult=1.9),'AB')
        self.assertEqual(signals(features(fixture([10.05,10.1,10.12,10.18,10.35],[55]*5))),'AC')
        self.assertEqual(signals(features(fixture([10.6,10.5,10.36,10.21],[120,45,42,37]))),'AD')
        self.assertNotIn('D',signals(features(fixture([10.6,10.5,9.88,10.21],[120,45,42,37]))))
        self.assertFalse(signals(features(fixture([13-i*.05 for i in range(60)]))))
        self.assertFalse(signals(features(fixture()),dd=70))

    def test_latest_break_and_expansion(self):
        f=features(fixture([10.6,10.5,10.36,10.21],[120,45,42,37]))
        f['breaks'].insert(0,dict(f['breaks'][0],mult=1.9,held=False))
        self.assertIn('D',signals(f))
        self.assertNotIn('D',signals(f,mult=1.8))
        f['pos']=33
        self.assertFalse(signals(f))
        self.assertIn('D',signals(f,pos=35))

    def test_incremental(self):
        def quote(a,b):
            return {'data':{'sym':{'qfqday':[[i,10] for i in range(a,b)]}}}
        old=quote(0,800)
        updated=merge_quotes(old,quote(771,801),'sym')
        self.assertEqual(history(updated,'sym'),history(quote(1,801),'sym'))
        changed=quote(771,801)
        history(changed,'sym')[3][1]=9
        self.assertIsNone(merge_quotes(old,changed,'sym'))
        self.assertIsNone(merge_quotes(old,quote(800,830),'sym'))

    def test_fail_closed(self):
        class Source:
            def quote(self,*args):
                return '示例',fixture()
            def equity(self,*args):
                raise ValueError('missing')
        self.assertEqual(inspect(Source(),'2025-12-31','600001','示例')[0],'财报待核验')
        with self.assertRaises(ValueError):
            validate(dict(schema=1,date='2025-12-31',rows=[],stats={'行情待核验':3000}))


if __name__=='__main__':
    unittest.main()
