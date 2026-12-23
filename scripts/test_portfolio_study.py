import unittest
from portfolio_study import simulate


class TestPortfolio(unittest.TestCase):
    def test_next_open_and_cost(self):
        days=list('abcd')
        prices={d:{'a':(10,10,10,11,9)} for d in days}
        prices['b']['a']=(10,9.5,10,11,9)
        result=simulate(days,prices,{'a':[('a',80)]},2,slots=1)
        self.assertAlmostEqual(result['net'],10/9.5*.999/1.001-1)
        self.assertEqual(result['open'],0)

    def test_gaps_and_limits(self):
        days=list('abcde')
        prices={'b':{'a':(10,10,10,11,9),'b':(10,11,11,11,9)},
                'd':{'a':(10,9,9,11,9)},'e':{'a':(9,9,9,9.9,8.1)}}
        result=simulate(days,prices,{'a':[('a',80),('b',90)]},2,slots=1,cost=0)
        self.assertAlmostEqual(result['drawdown'],-.1)
        self.assertEqual(result['counts']['开盘涨停'],1)
        self.assertEqual(result['counts']['缺行情持有日'],1)
        self.assertEqual(result['counts']['跌停顺延日'],1)
        self.assertEqual(result['counts']['退出'],1)

    def test_no_lookahead(self):
        d=list('abc')
        prices={'b':{'a':(10,10,10,11,9)}}
        self.assertEqual(simulate(d,prices,{'b':[('a',80)]},2)['net'],0)
        with self.assertRaises(ValueError):
            simulate(d[::-1],prices,{},2)


if __name__=='__main__':
    unittest.main()
