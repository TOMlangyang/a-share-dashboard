from datetime import datetime
import unittest

from warm_history import cutoff,stage,fallback
from quant_market import history,append_close


class StageTest(unittest.TestCase):
    def setUp(self):
        self.sym='sh600000'
        self.day='2026-12-22'
        self.today='2026-12-23'
        self.qt=['']*80
        self.qt[1:7]=['模拟','600000','11','10','11','32']
        self.qt[30]='20261223115500'
        self.qt[33]=self.qt[34]='11'
        self.qt[36]='32'
        self.obj={'data':{self.sym:{'qt':{self.sym:self.qt},
            'qfqday':[[self.day,10,10,10,10,22],[self.today,11,11,11,11,32]]}}}

    def test_cutoff(self):
        idx={'data':{'sh000001':{'day':[[self.day],[self.today]]}}}
        self.assertEqual(cutoff(idx,datetime(2026,12,23,11)),self.day)
        idx['data']['sh000001']['day'].pop()
        self.assertEqual(cutoff(idx,datetime(2026,12,23,8)),self.day)

    def test_no_intraday(self):
        staged=stage(self.obj,'600000',self.day,self.today)
        self.assertEqual(len(history(staged,self.sym)),1)
        self.assertNotIn('qt',staged['data'][self.sym])
        def append():
            return append_close(staged,self.sym,self.qt,self.day,self.today)
        self.assertIsNone(append())
        self.qt[30]='20261223150001'
        self.assertEqual(history(append(),self.sym)[-1][0],self.today)
        self.qt[4]='9'
        self.assertIsNone(append())

    def test_fallback(self):
        class Feed:
            def fetch(self,url):
                if 'qfq.js' in url:
                    return dict(total=1,data=[dict(d='2020-01-01',f='1')])
                return [dict(day=d,open=10,close=10,high=11,low=9,volume=1000) for d in ('2026-12-22','2026-12-23')]
        obj=fallback(Feed(),'600000',self.day,self.today)
        self.assertEqual(obj['provider'],'sina')
        self.assertEqual(history(obj,self.sym),[[self.day,10,10,11,9,10]])
        self.assertNotIn('qt',obj['data'][self.sym])

    def test_wrong_code_and_missing(self):
        with self.assertRaises(ValueError):stage(self.obj,'600000','2026-12-21',self.today)
        self.qt[2]='600001'
        with self.assertRaises(ValueError):stage(self.obj,'600000',self.day,self.today)


if __name__=='__main__':
    unittest.main()
