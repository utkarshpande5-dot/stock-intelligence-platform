"""Offline, deterministic tests for swing and AI research."""
from datetime import date, timedelta
import unittest
import numpy as np
import pandas as pd
import app
from screeners.swing import (CONFIG, FEATURES, StrategyBook, assess, measures, fixed_rule,
                             levels, outcomes, partitions, spaced)
from services.saved_scan import track_versions
from services.market_panel import _coverage


def trend_bars(n=800):
    c=np.linspace(50.,120.,n)
    frame=pd.DataFrame(dict(Open=c-.1,High=c+1, Low=c-1, Close=c, Volume=110000.),
                       index=pd.bdate_range(end='2026-12-24',periods=n))
    frame.iloc[-1]=[121,124,120,123.5,250000.]
    return frame


def artificial(start,days,reverse=False):
    rows=[]
    for i in range(days):
        for k in range(12):
            values={field:0.0 for field in FEATURES}
            values['slope']=1.0 if (i+k)%2 else -1.0
            d=start+timedelta(days=i)
            rows.append(dict(values,security=str(k),bar=i*10,day=d,end=d+timedelta(days=9),
                             net=values['slope']*(-1 if reverse else 1),exit_code=3))
    return pd.DataFrame(rows)


class StrategyTests(unittest.TestCase):
    def test_fixed_excludes_current_candle_from_breakout_and_volume(self):
        b=trend_bars()
        m=measures(b,CONFIG)
        self.assertTrue(fixed_rule(m,CONFIG).iloc[-1])
        self.assertAlmostEqual(m.previous_high.iloc[-1],b.High.iloc[-21:-1].max())
        self.assertAlmostEqual(m.volume_ratio.iloc[-1],250000/110000)
        before=measures(b.iloc[:-1],CONFIG)
        pd.testing.assert_frame_equal(before,m.iloc[:-1])
        b.iloc[-1,b.columns.get_loc("Volume")]=80000
        self.assertFalse(fixed_rule(measures(b,CONFIG),CONFIG).iloc[-1])

    def test_open_optional_for_legacy_screen(self):
        b=trend_bars()
        b.iloc[0,0]=np.nan
        self.assertEqual(len(app.clean_bars(b,b.index[-1].date())),len(b))
        result,_=outcomes(b.drop(columns='Open'),np.ones(len(b)),np.array([1]),CONFIG)
        self.assertTrue(np.isnan(result[0]))

    def test_fills_stops_and_costs(self):
        b=pd.DataFrame([[100.,100.2,99.8,100.]]*11,columns=['Open','High','Low','Close'])
        def simulate():
            a,r=outcomes(b,np.ones(len(b)),np.array([0]),CONFIG)
            return a[0],r[0]
        stop,target,risk=levels(100,1,CONFIG)
        self.assertAlmostEqual((target-100-.3)/risk,2)
        self.assertAlmostEqual(simulate()[0],-.3/risk)
        self.assertEqual(simulate()[1],3)
        b.loc[1,'High']=110
        self.assertAlmostEqual(simulate()[0],2)
        self.assertEqual(simulate()[1],2)
        b.loc[1,'Low']=94
        self.assertAlmostEqual(simulate()[0],-1)
        b.loc[1]=[100.,100.2,99.8,100.]
        b.loc[2]=[90,101,89,100]
        self.assertLess(simulate()[0],-5)
        b.loc[2]=[106,109,92,100]
        self.assertAlmostEqual(simulate()[0],2)
        b.loc[1]=[102,103,99,100]
        self.assertTrue(np.isnan(simulate()[0]))
        self.assertTrue(np.isnan(outcomes(b,np.ones(len(b)),np.array([1]),CONFIG)[0][0]))

    def test_separation(self):
        d=date(2026,12,24)
        s=d-timedelta(days=CONFIG['test_days'])
        frame=artificial(s-timedelta(days=40),260)
        train,test,first,boundary=partitions(frame,d,CONFIG)
        self.assertTrue((train.end<boundary).all())
        self.assertTrue((test.day>=boundary).all())
        self.assertTrue((test.end<=d).all())
        self.assertFalse(set(test.index)&set(train.index))
        f=pd.DataFrame({'security':['A','A','B','A','A'],'bar':[0,1,1,9,10]})
        self.assertEqual(spaced(f,10).index.tolist(),[0,2,4])

    def test_tree_learns_without_reading_later_results(self):
        start=date(2025,1,1)
        train=artificial(start,80)
        s=date(2026,1,1)
        test=artificial(s,80)
        current=pd.DataFrame([dict({k:0 for k in FEATURES},slope=a,isin=str(a),
                                   ticker=str(a)+'.NS',fixed=False,exchange="NSE") for a in [1,-1]])
        current['volume_ratio']=1.
        def run(t,blockers=None):
            return assess(train,t,current,s+timedelta(days=40),CONFIG,blockers or [])
        good=run(test)
        self.assertEqual(good['status'],'Paper research')
        self.assertEqual([i['ticker'] for i in good['picks']],['1.NS'])
        self.assertEqual(good['conditions'][0][0],'slope')
        bad=run(artificial(s,80,True))
        self.assertEqual(good['conditions'],bad['conditions'])
        self.assertTrue(bad['checks'])
        self.assertFalse(bad['picks'])
        self.assertFalse(run(test,['Partial data'])['picks'])
        self.assertFalse(run(test.iloc[:15])['picks'])

    def test_current_and_history_choose_one_venue(self):
        book=StrategyBook(20,50000)
        for exchange,ticker in [('BSE','A.BO'),('NSE','A.NS')]:
            book.record(dict(exchange=exchange,ticker=ticker,isin='A',symbol='A',name='A'),trend_bars())
        self.assertEqual(len(book.series),1)
        self.assertEqual(len(book.latest),2)
        d=book.finish('2026-12-24',[])
        self.assertEqual([v["ticker"] for v in d['fixed']],['A.NS'])
        self.assertTrue(d['ai']['checks'])
        self.assertEqual(d['errors'],0)

    def test_history_retention(self):
        prior=None
        for i in list(range(26))+[25]:
            current={'session':str(date(2026,11,1)+timedelta(days=i)),'scope_id':'directory',
                     'strategies':{'config':CONFIG,'ai':{'status':'Withheld','picks':[],
                      'conditions':[['trend','>',1.0]],'test':{'mean':None,'trades':0}}}}
            track_versions(current,prior)
            prior=current
        history=current['strategies']['history']
        self.assertEqual(len(history),20)
        self.assertEqual(len({r['session'] for r in history}),20)
        self.assertEqual(len({r['version'] for r in history}),1)

    def test_coverage_totals(self):
        sample=[('NSE','',0,'No price history',0,0,'—'),
                ('BSE','2026-12-24',0,'Below price or volume filter',10,1000,'—'),
                ('NSE','2026-12-24',0,'Some inputs missing',100,70000,'Need cap'),
                ('NSE','2026-12-24',1,'Matched',100,70000,'Match')]
        df=pd.DataFrame(sample,columns=['exchange','session','evaluated','status','close','avg_volume','Tight'])
        s=_coverage(df,df.status.isin(['Matched','Some inputs missing']),['Tight'],20,50000)
        self.assertEqual(s[s.Group=='Exclusions'].Total.sum(),2)
        self.assertEqual(s[s.Group=='Inputs'].Total.sum(),1)
        self.assertTrue((s.Total==s.NSE+s.BSE).all())


if __name__=='__main__':
    unittest.main()
