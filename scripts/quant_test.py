import json
import subprocess
import unittest
from datetime import date, timedelta
from quant import collect, features, validate, check_partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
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
    def test_export_controls(self):
        html=Path('data/quant/index.html').read_text()
        view=Path('data/quant/view.js').read_text()
        self.assertIn('id="csv"',html)
        self.assertNotIn('id="txt"',html)
        self.assertNotIn("el('txt')",view)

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
        class Source:
            blocked=set()
            def quote(self,code,*args,**kwargs):
                assert code=='600002'
                return '模拟',fixture()
            def fetch(self,url):
                return {'result':{'data':[dict(SECURITY_CODE='600002',TOTAL_PARENT_EQUITY=10,
                    NOTICE_DATE='2025-10-30',REPORT_DATE='2025-09-30',SECURITY_NAME_ABBR='模拟')]}}
        prior=dict(checked=['600001'],rows=[{'code':'600001'}])
        src=Source()
        with TemporaryDirectory() as d:
            src.root=Path(d)
            result=collect(src,'2025-12-31',{'600001':'原有','600002':'模拟'},prior,float('inf'))
            self.assertEqual(len(result['rows']),2)
            self.assertEqual(result['unknown'],[])
            self.assertEqual(result['checked'],['600001','600002'])

    def test_partial(self):
        import quant
        keys=[str(i).zfill(6) for i in range(1,1101)]+[str(i) for i in range(600000,601100)]
        with TemporaryDirectory() as d, patch.object(quant,'STORE',Path(d)/'store'), patch.object(quant,'OUT',Path(d)/'out'):
            obj=dict(schema=1,date='2025-12-31',partial=True,stats={'通过':1,'范围外':99,'行情待核验':2100},
                     checked=keys[:100],rows=[{'code':keys[0]}],unknown=[{'code':k} for k in keys[100:]])
            check_partial(obj)
            with self.assertRaises(ValueError):
                validate(obj)
            quant.save(quant.OUT/'day.json',obj)
            quant.publish()
            self.assertTrue((quant.STORE/'partial.json').exists())
            self.assertFalse((quant.STORE/'index.json').exists())
            formal=dict(obj,partial=False,stats={'通过':1,'范围外':2199},checked=keys,unknown=[])
            quant.save(quant.OUT/'day.json',formal)
            quant.publish()
            self.assertFalse((quant.STORE/'partial.json').exists())
            quant.save(quant.OUT/'day.json',obj)
            with self.assertRaises(ValueError):
                quant.publish()

    def test_batch_close(self):
        from quant_market import append_close,parse_batch,history
        qt=['']*80
        qt[1],qt[2],qt[3],qt[4],qt[5]='模拟','600001','10','9','9.5'
        qt[6]=qt[36]='100'
        qt[30],qt[33],qt[34]='20251231150100','10.1','9.3'
        raw='v_sh600001="'+ '~'.join(qt)+'";'
        q=parse_batch(raw)['sh600001']
        obj={'data':{'sh600001':{'day':[['2025-12-30',9,9]]}}}
        def append():
            return append_close(obj,'sh600001',q,'2025-12-30','2025-12-31')
        self.assertEqual(history(append(),'sh600001')[-1][0],'2025-12-31')
        q[4]='8'
        self.assertIsNone(append())
        q[4]='9'
        q[1]='XD模拟'
        self.assertIsNone(append())

    def test_scope(self):
        self.assertTrue(all(main_board(c) for c in ['600000','000002','003001','605001']))
        self.assertFalse(any(main_board(c) for c in ['300000','688123','920001','60001']))
        self.assertTrue(all(risk_name(n,"600000") for n in ['*ST示例','退市示例','ＳＴ模拟']))
        record=dict(SECURITY_CODE='000002',SECURITY_NAME_ABBR='模拟亏损',TOTAL_PARENT_EQUITY=5,
                    REPORT_DATE='2025-09-30',NOTICE_DATE='2025-10-31',PE=-1,NET_PROFIT=-5)
        later=dict(record,NOTICE_DATE='2026-01-10',REPORT_DATE='2025-12-31',TOTAL_PARENT_EQUITY=-1)
        self.assertEqual(parse_equity({'result':{'data':[later,record]}},'000002','2025-12-31')[0],5)

    def test_models(self):
        from quant_signals import technical
        bars=fixture()
        bars=[(d,hi+step,lo+step,c+step,v,t) for i,(d,hi,lo,c,v,t) in enumerate(bars)
              for step in [2 if i<700 else 0]]
        f=features(bars)
        f['research'].update(technical(bars))
        self.assertIn('A',signals(f))
        self.assertNotIn('A',signals(f,dd=70))
        f['research'].update(volRank250=8)
        self.assertIn('B',signals(dict(f,dd=3,age=1)))
        f['research'].update(slope=-1,longSlope=-1,ma60=11)
        self.assertFalse(signals(f))
        self.assertFalse(signals(features(fixture([13-i*.05 for i in range(60)]))))

    def test_latest_break_and_expansion(self):
        f=features(fixture([10.6,10.5,10.36,10.21],[120,45,42,37]))
        f['breaks'][0].update(rank=13)
        f['breaks'].insert(0,dict(f['breaks'][0],mult=1.9,held=False))
        self.assertIn('H',signals(f))
        self.assertNotIn('H',signals(f,mult=1.8))
        f.update(pos=55,reb=50,age=0)
        self.assertIn('H',signals(f))
        f['breaks'][1]['pos']=38
        self.assertNotIn('H',signals(f))
        self.assertIn('H',signals(f,pos=35))

    def test_history_boundaries(self):
        from quant import classify_price
        from quant_context import measures,compare
        from quant_signals import technical
        for n in [1,2,5,19,20,21,25,39,40,41,59,60,61,80,120,140,250,500,749,750,751,800]:
            bars=fixture()[-n:]
            class Mock:
                def quote(self,*a,**kw):
                    return '样本',bars
            state,f=classify_price(Mock(),'600001',bars[-1][0],False)
            self.assertEqual(state,'候选')
            f['research'].update(technical(bars))
            compare(f,bars,{}, {}, [],[])
            measures(bars)
            self.assertEqual(f['research']['sample'],n)
            self.assertEqual('rank750' in f['research'],n>=750)
            self.assertEqual('ma250' in f['research'],n>=250)
            self.assertEqual(f['mult'] is None,n<21)
            self.assertEqual(f['q'] is None,n<40)
            self.assertLess(f['age'],n)
            json.dumps(f,allow_nan=False)
        f=features(fixture()[-60:])
        f['research'].update(technical(fixture()[-60:]))
        f.update(pos=5,rank=10,reb=2,age=1,dd=5,q=.6)
        f['research']['volRankAvailable']=5
        self.assertIn('B',signals(f))
        self.assertEqual(features(fixture())['age'],619)

    def test_same_day_expansion(self):
        f=features(fixture([10.2,10.1,10.3,10.2,10.4],[32,77,32,80,54]))
        self.assertGreater(f['five'],1.5)
        self.assertFalse(f['rising'])
        f['research'].update(before5=dict(pos=10,reb=10),closePos=85)
        self.assertNotIn('E',signals(dict(f,rising=True)))

    def test_boards(self):
        from quant_info import boards
        class Labels:
            def fetch(self,url):
                def row(name,level=0,precise=0,hidden=0):
                    return dict(SECURITY_CODE='600001',BOARD_NAME=name,BOARD_LEVEL=level,
                                BOARD_TYPE='行业' if level else None,IS_PRECISE=precise,IS_HIDE=hidden)
                return dict(result=dict(pages=1,data=[row('医药',1),row('化学制剂Ⅲ',3),
                    row('AI制药',0,1),row('芯片',0,1),row('综合指数'),row('隐藏',0,1,1)]))
        self.assertEqual(boards(Labels(),['600001','600002']),
                         {'600001':dict(industry='化学制剂',themes=['AI制药','芯片'])})

    def test_score(self):
        from quant_info import enrich
        f=features(fixture([10.5],[70]))
        x=f['research']
        self.assertAlmostEqual(x['ret20'],5)
        self.assertTrue(all(0<=x['rank'+str(n)]<=100 for n in (120,250,500,750)))
        class Index:
            def fetch(self,url):
                if 'sh000300' in url:
                    return {'data':{'sh000300':{'day':[[r[0],100,100] for r in fixture()[-100:]]}}}
                raise OSError('no labels')
        f['code']='600001'
        enrich(Index(),dict(date='2025-12-31',rows=[f]),None)
        self.assertEqual(x['excess20'],5)
        self.assertNotIn('industry',f)
        src="""const {evaluate,rate,grade}=require('./data/quant/model.js');
        const assert=require('assert'),r=JSON.parse(require('fs').readFileSync(0,'utf8'));
        const v=rate(r,{D:'测试'});
        assert.equal(v.parts.length,9);
        assert.equal(v.parts.reduce((a,b)=>a+b.weight,0),100);
        assert(v.score>=0&&v.score<=100);
        assert.equal(v.grade,grade(v.score));
        assert.deepEqual([90,89,80,70,60,59].map(grade),['S','A','A','B','C','D']);
        assert.equal(v.score,rate({...r,industry:'test',equity:0,pe:-1},{D:'测试'}).score);
        delete r.research;
        const old=rate(r,{D:'测试'});assert(old.available<v.available&&Number.isFinite(old.score))"""
        subprocess.run(['node','-e',src],input=json.dumps(f),text=True,check=True)

    def test_incremental(self):
        def quote(a,b):
            return {'data':{'sym':{'qfqday':[[i,10] for i in range(a,b)]}}}
        old=quote(0,800)
        updated=merge_quotes(old,quote(771,801),'sym')
        self.assertEqual(history(updated,'sym'),history(quote(0,801),'sym'))
        changed=quote(771,801)
        history(changed,'sym')[3][1]=9
        self.assertIsNone(merge_quotes(old,changed,'sym'))
        self.assertIsNone(merge_quotes(old,quote(800,830),'sym'))

    def test_alternate_adjustment_and_guards(self):
        from quant_market import alternate_history, decode_factors, parse_quote, Market
        qt=['']*80
        qt[1],qt[2],qt[3],qt[6],qt[30]='测试','600001','10','35','20251231150500'
        qt[33],qt[34]='10.1','9.9'
        sym='sh600001'
        raw=[dict(day=dt,open=c,close=c,high=h,low=l,volume=v*100) for dt,h,l,c,v,_ in fixture()]
        factors=dict(total=2,data=[dict(d='2025-01-01',f='1'),dict(d='1900-01-01',f='2')])
        encoded=('var '+sym+'qfq='+json.dumps(factors)+';/* ignore */').encode()
        self.assertEqual(decode_factors(encoded,sym),factors)
        with self.assertRaises(ValueError):
            decode_factors(encoded,'sh600002')
        def convert():
            return alternate_history(sym,'2025-12-31',qt,raw,factors)
        self.assertEqual(len(parse_quote(alternate_history(sym,"2025-12-31",qt,raw[-30:],factors),sym,"2025-12-31")[1]),30)
        data=convert()
        name,bars=parse_quote(data,sym,'2025-12-31')
        self.assertEqual(bars[0][3],5)
        self.assertEqual(bars[-1][3:5],(10,35))
        with TemporaryDirectory() as root:
            src=Market(root,0)
            src.closes[sym]=qt
            with patch.object(src,'fetch',side_effect=[OSError('unavailable'),raw,factors]):
                self.assertEqual(src.quote('600001','2025-12-31')[1],bars)
            self.assertEqual(src.providers['600001'],'sina')
            self.assertEqual(src.quote('600001','2025-12-31',local_only=True)[1],bars)
        qt[6]='500'
        with self.assertRaises(ValueError):convert()
        qt[6]='35'
        raw[-1]['day']='2025-12-30'
        with self.assertRaises(ValueError):convert()
        raw[-1]['day']='2025-12-31'
        factors['data'][0]['d']='2026-01-01'
        with self.assertRaises(ValueError):convert()

    def test_progress_isolation(self):
        from quant import changed
        class Cache:
            blocked=set()
        src=Cache()
        before=dict(checked=['600001','600002'],nonpositive=['600002'],stats={'通过':1,'归母净资产非正':1},
                    rows=[dict(code='600001',research=dict(excess20=2))],unknown=[])
        with TemporaryDirectory() as root:
            src.root=Path(root)
            after=collect(src,'2025-12-31',dict.fromkeys(before['checked'],'模拟'),before,0)
        self.assertFalse(changed(before,after))
        after['rows'][0]['research']['excess20']=3
        self.assertTrue(changed(before,after))
        self.assertEqual(before['rows'][0]['research']['excess20'],2)
        self.assertEqual(after['stats']['归母净资产非正'],1)

    def test_coverage_and_rotation(self):
        from quant import balance
        queued=['600001','600002','000002','000003']
        self.assertEqual(balance(queued,['000001'],'seed')[0][0],'6')
        self.assertEqual(sorted(balance(queued,[],'seed')),sorted(queued))
        # Global missing rate 7.3%, but all the holes are in Shanghai.
        data=dict(schema=1,date='2025-12-31',checked=[str(x) for x in range(600000,600940)]+
                  [str(x).zfill(6) for x in range(1100)],
                  unknown=[dict(code=str(x)) for x in range(600940,601100)],
                  stats={'通过':1,'范围外':2039,'行情待核验':160},rows=[{'code':'600000'}])
        check_partial(data)
        with self.assertRaises(ValueError):validate(data)
        data['unknown'][0]=data['unknown'][1]
        with self.assertRaises(ValueError):check_partial(data)

    def test_pullback_scoring_window(self):
        f=features(fixture([10.6,10.5,10.36,10.21],[120,45,42,37]))
        src="""const {evaluate,rate,context}=require('./data/quant/model.js');
        const assert=require('assert'),r=JSON.parse(require('fs').readFileSync(0,'utf8'));
        r.box=false;r.breaks[0].rank=10;
        const hits=evaluate(r);
        assert.deepEqual(Object.keys(hits),['H']);
        const a=rate(r,hits);
        assert.equal(a.best,'回踩观察');
        r.q=1.1;
        assert.equal(rate(r,hits).parts[2].value,a.parts[2].value);
        r.breaks[0].quiet=.69;
        assert(rate(r,hits).parts[2].value<a.parts[2].value);
        r.research={slope:-3,longSlope:-5,ma60:12,lift:-2};
        const ctx=context(r);
        assert.equal(ctx.trend,'中长期下行');
        assert(ctx.dryDays>=0&&ctx.dryDays<=20);
        assert.equal(ctx.p1,12);assert(ctx.room>0);
        assert.equal(context({...r,breaks:[],research:{}}).room,null);
        assert.equal(ctx.s1,r.breaks[0].line);
        assert.equal(context({...r,provider:'sina'}).source,'新浪前复权')"""
        subprocess.run(['node','-e',src],input=json.dumps(f),text=True,check=True)

    def test_launch_and_high_turn(self):
        from quant_signals import technical
        bars=fixture([10.4,10.75],[180,180])
        bars=[(*r[:-2],v,v/60*.9) for i,r in enumerate(bars)
              for v in [60 if 765<=i<798 else r[4]]]
        f=features(bars)
        self.assertGreater(f['turn'],1)
        f['research'].update(technical(bars,10.5))
        f['research'].update(before5=dict(pos=5,reb=10),closePos=90)
        self.assertIn('E',signals(f))
        self.assertIn('E',signals(f,turn=0))
        self.assertAlmostEqual(f['research']['launches'][0]['turnMult'],3)
        self.assertNotIn('E',signals(f,mult=3.1))
        self.assertNotIn('E',signals(f,quiet=.5,turn=.5))
        self.assertNotIn('E',signals(dict(f,pct=-3)))
        self.assertIsNone(f['research'].get('hold3'))
        self.assertFalse(technical(fixture([10.5],[180]))['launches'])

    def test_archives(self):
        from quant_context import board_signal
        bars=fixture([11]+[10.2]*5,[120]+[45]*5)
        calendar=[r[0] for r in reversed(bars[-250:])]
        days=[{'up':{},'down':{},'broken':{}} for _ in calendar]
        days[5]['up']['600001']={'streak':1}
        def calc():return board_signal('600001',days,calendar,bars)
        self.assertEqual(calc()['j'],'已确认')
        self.assertEqual(calc()['up30'],1)
        days[50]={}
        self.assertNotIn('up60',calc())
        self.assertEqual(calc()['j'],'前60日待核验')
        days[40]['up']['600001']={'streak':2}
        self.assertNotIn('j',calc())
        self.assertTrue(calc()['repeat'])

    def test_all_new_models(self):
        from quant_signals import technical
        bars=fixture()
        f=features(bars)
        f['research'].update(technical(bars))
        src="""const {evaluate,rate}=require('./data/quant/model.js');
        const assert=require('assert'),base=JSON.parse(require('fs').readFileSync(0,'utf8'));
        const z={pos:15,dd:25,age:2,reb:8,rank:10},strong={mult:2.5,pct:3,strong:true,previous:0};
        const cases={
        C:[{vcp:true},{},{...z}],
        D:[{before:z,closePos:82,mult60:1.9},{},strong],
        F:[{ret20:1,excess20:6,peer20:4,defense:1,freshLow:false,rsChange:2,udMean:2,peerCount:12,ma20:9},{},z],
        G:[{before:z,closePos:80,break60:true,platform:9},{},strong],
        I:[{reclaim:{line:9.9,days:2},closePos:85},{},{...z,...strong}],
        J:[{second:[{...z,days:6,mult:3,quiet:.6,high:9}],closePos:80},{},strong],
        K:[{},{j:'已确认',pull:6,pullRatio:.4}],
        L:[{ret20:3},{repeat:true,upCount:3},z],
        M:[{},{repair:true,lastDown:3}],
        N:[{},{recapture:true},{mult:2}]};
        for(const [s,[data,limits,over]] of Object.entries(cases)){
          const r={...base,...over,research:{...base.research,rank250:10,rank500:10,rank750:10,...data},limits};
          const hits=evaluate(r);
          assert(hits[s],s);
          const a=rate(r,hits);
          assert(a.score>=0&&a.score<=100&&a.parts.length===9);
          assert.equal(rate({...r,finance:{risk:'高'}},hits).score,a.score);
          if(s==='D'){
            assert(!evaluate({...r,previous:2.1}).D);
            assert(!evaluate({...r,pct:-2}).D);
            assert(!evaluate({...r,research:{...r.research,upper:50}}).D);
          }
        }
        assert(!evaluate({...base,limits:{j:'前60日待核验'}}).K);
        assert(!evaluate({...base,research:{peerCount:2,peer20:4}}).F);
        const ctx=require('./data/quant/model.js').context({...base,research:{support:9,pressure:10.5,resistance:12}});
        assert.equal(ctx.p1,10.5);assert.equal(ctx.p2,12);
        assert(ctx.ratio<1);"""
        subprocess.run(['node','-e',src],input=json.dumps(f),text=True,check=True)

    def test_finance_trends(self):
        from quant_risk import trend
        records=[]
        for year,net in [(2024,-1),(2025,2)]:
            for q,d in enumerate(('03-31','06-30','09-30','12-31'),1):
                dt=f'{year}-{d}'
                records.append(dict(REPORT_DATE=dt,NOTICE_DATE=dt,INDUSTRY_NAME='电池',
                    PARENT_NETPROFIT=net*q*1e8,NETCASH_OPERATE=net*q*1e8,
                    TOTAL_OPERATE_INCOME=(10+net)*q*1e8,DEBT_ASSET_RATIO=50))
        day='2025-12-31'
        f=trend(records,day,day)
        self.assertEqual(f['profit'],8)
        self.assertEqual(f['quarter'],2)
        self.assertIn('同比扭亏',f['tags'])
        records[-1]['NOTICE_DATE']='2026-02-01'
        self.assertEqual(trend(records,day,day)['risk'],'待核验')

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            validate(dict(schema=1,date='2025-12-31',rows=[],stats={'行情待核验':3000}))


if __name__=='__main__':
    unittest.main()
