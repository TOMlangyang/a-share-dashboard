import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from datetime import datetime
from quant_market import CN
from quant_archive import hints,price_mark
from quant_roster import checked,BASE
from quant_context import events,board_signal
from quant_forward import compare,freeze,track
from quant_replay import outcome,cohort,limit,series,stats
from quant_test import fixture


class ResearchTest(unittest.TestCase):
    def test_roster(self):
        base=json.loads(BASE.read_text())
        for k in ('6','0'):
            self.assertEqual(checked(list(base[k].items()),k),base[k])
        with self.assertRaises(ValueError):
            checked([('600000','样本')],'6')

    def test_supplement(self):
        d='2026-12-02'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            f=p/(d+'.json')
            payload=dict(date=d,source='x',kind='up',count=1,data=[dict(code='600001',streak=2)])
            f.write_text(json.dumps(payload))
            def load():
                return events([d],p/'primary',p,p/'prices')[0]
            self.assertEqual(set(load()),{'up'})
            f.write_text(json.dumps(dict(payload,count=2)))
            self.assertEqual(load(),{})
            f.write_text(json.dumps(dict(payload,date='2026-12-01')))
            self.assertEqual(load(),{})
            f.write_text(json.dumps(payload))
            (p/'primary').mkdir()
            (p/'primary'/f.name).write_text(json.dumps(dict(date=d,status='verified',summary=dict(up=0),stocks=dict(up=[]))))
            self.assertEqual(load()['up'],{})

    def test_ticker_absence(self):
        bars=fixture([11]+[10.2]*5,[120]+[45]*5)
        dates=[r[0] for r in reversed(bars[-250:])]
        days=[{'up':{}} for _ in dates]
        days[5]['up']['600001']={'streak':1}
        def board():return board_signal('600001',days,dates,bars)
        days[50]={'leads':{'up':{'600001'}}}
        self.assertEqual(board()['j'],'前60日待核验')
        self.assertEqual(board()['pendingUp'],1)
        days[50]={'marks':{'600002':[10,10,10,11,9]}}
        self.assertNotIn('up60',board())
        days[50]['marks']['600001']=[10,10,10,11,9]
        self.assertEqual(board()['j'],'已确认')
        days[3]={}
        self.assertNotEqual(board()['j'],'已确认')

    def test_quote(self):
        q=['']*50
        q[1:7]=['正常','600001','10','10','10','500']
        q[30]='20261222150100'
        q[33:35]=['11','9']
        q[36]='500'
        q[47:49]=['11','9']
        def mark():return price_mark(q,'600001','2026-12-22')
        self.assertEqual(mark(),[10,10,10,11,9])
        q[30]='20261222145959'
        self.assertIsNone(mark())
        with self.assertRaises(ValueError):
            hints([dict(limit_time=1,code='600001',name='示例')],'2026-12-22')

    def test_execution(self):
        days=list('abcdef')
        index={d:[100,100] for d in days}
        marks={d:[10,10,10,10,1] for d in days}
        def run():return outcome(days,0,5,marks,index,20)
        self.assertAlmostEqual(run()['net'],-.002)
        self.assertEqual(limit(10.05,'1.10'),11.06)
        marks['b']=[11,11,11,11,1]
        self.assertEqual(run()['status'],'开盘涨停')
        marks['b']=[10,10,10,10,1]
        marks['f']=[10,9,10,9,1]
        self.assertEqual(run()['status'],'收盘跌停')
        del marks['d']
        self.assertEqual(run()['status'],'停牌或缺日线')
        data=list(cohort([('a','A'),('b','C'),('f','B')],days,marks,index,20,'600001',5))
        self.assertEqual([r['date'] for r in data],['a','f'])
        self.assertEqual(stats(data)['valid'],0)

    def test_forward(self):
        self.assertEqual(compare([None])[1],None)
        self.assertAlmostEqual(compare([[10,10,10,11,9],[8,8,8,8.8,7.2]])[1],-.002)
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            obj=dict(date='2026-12-22',updated='first',checked=[],unknown=[],rows=[],partial=True)
            freeze(obj,datetime(2026,12,22,17,tzinfo=CN),root,'1')
            freeze(dict(obj,updated='second'),datetime(2026,12,22,18,tzinfo=CN),root,'2')
            self.assertEqual(json.loads((root/'observations/2026-12-22.json').read_text())['snapshot'],'first')
            track(root,['2026-12-22','2026-12-23'])
            self.assertFalse((root/'outcomes').exists())


if __name__=='__main__':
    unittest.main()
