"""Version 1.5 regression tests. All fixtures are local and deterministic."""
from datetime import date,timedelta
from unittest import TestCase
import numpy as np
import pandas as pd

from screeners.swing import CONFIG, StrategyBook, spaced, stats
from screeners.competition import (candidates, FAMILIES, FIELDS, COLUMNS, journal,
                                   plan, window, compete, rank_families, replay, analysis)
from services.context import features, hourly, industry_map, market


def observations():
    # Independent of market data. A clear positive branch on alternating dates.
    rows=[]
    for i in range(100):
        for k in range(12):
            d=date(2023,1,1)+timedelta(days=14*i)
            values={f:0.5 for f in FIELDS}
            values.update(high_gap=1.,volume_ratio=2.,slope=1.0 if (i+k)%2 else -1.0)
            v=values['slope']
            rows.append(dict(values,security=str(k),ticker='M'+str(k)+'.NS',bar=i*10,day=d,
                   end=d+timedelta(days=12),net=v,exit_code=3,fixed=True,entered=d+timedelta(days=1),
                   exited=d+timedelta(days=8),entry=100.,stop=98.,target=105.,exit_price=100+v*2.,
                   risk=2.,previous=99.,open_exit=100.,calendar_gap=1,gap=False,both=False,split=False,
                   dividend=False,actions_known=True))
    return pd.DataFrame(rows)


class ResearchTests(TestCase):
    def test_breadth(self):
        values=[dict(ticker=str(i)+'.NS',isin=str(i),day='2026-12-24',above50=True,above200=True,
                     ret=5 if i<5 else 1) for i in range(30)]
        rows=values+[dict(values[0],ticker='0.BO',ret=-50),dict(values[1],day='2026-12-23')]
        data=market(rows,'2026-12-24',({str(i):'Sector' for i in range(5)},['test']))
        self.assertEqual((data['regime'],data['count'],data['mapped']),('Bullish',30,5))
        self.assertEqual(data['sectors'][0]['edge'],4.)
        self.assertEqual(market(values,'2026-12-24',limited=True)['regime'],'Unavailable')
        self.assertEqual(market(values[:5],'2026-12-24')['regime'],'Unavailable')
        red=[dict(r,ret=-2,above200=False,above50=False) for r in values]
        self.assertEqual(market(red,'2026-12-24')['regime'],'Bearish')
        self.assertEqual(market(red[:15]+values[15:],'2026-12-24')['regime'],'Sideways')
        self.assertFalse(market(red,'2026-12-24')['sectors'])

    def test_classifications(self):
        src=b'Industry,ISIN Code\nBanks,INE466L01038\nBad,garbage\n=x,INE466L01039'
        self.assertEqual(industry_map(src),{'INE466L01038':'Banks'})

    def test_hour_validation_and_truncated_last_bar(self):
        days=pd.bdate_range('2026-12-17','2026-12-24',tz='Asia/Kolkata')
        times=[d+pd.Timedelta(minutes=555+60*k) for d in days for k in range(7)]
        bars=pd.DataFrame({'Close':np.arange(len(times))+30.},index=times)
        bars.iloc[-1,0]=.1
        r=hourly(bars,'2026-12-24')
        self.assertEqual(r['direction'],'Bullish')
        self.assertEqual(r['close'],bars.iloc[-2,0])
        self.assertEqual(hourly(bars.iloc[:-2],'2026-12-24')['direction'],'Unknown')
        self.assertEqual(hourly(bars.tz_localize(None),'2026-12-24')['direction'],'Unknown')
        self.assertEqual(hourly(bars,'2026-12-25')['direction'],'Unknown')

    def test_weekly_causality_and_flow(self):
        idx=pd.bdate_range(end='2026-12-18',periods=290)
        c=np.linspace(40,70,len(idx))
        bars=pd.DataFrame(dict(Open=c-.2,Close=c,Low=c-1,High=c,Volume=65000.),index=idx)
        full=features(bars)
        self.assertTrue(np.isclose(full.flow.iloc[-1],1))
        self.assertEqual(full.week_gap.iloc[-2],full.week_gap.iloc[-5])
        pd.testing.assert_frame_equal(features(bars.iloc[:-1]),full.iloc[:-1])

    def test_disjoint_windows(self):
        b=date(2026,6,27)
        sample=observations()
        prev=None
        for start,left,right in plan(b,CONFIG):
            if prev: self.assertEqual(prev,left)
            prev=right
            train,test=window(sample,start,left,right)
            self.assertLess(train.end.max(),left)
            self.assertGreaterEqual(test.day.min(),left)
            self.assertLess(test.end.max(),right)
            self.assertFalse(set(train.index)&set(test.index))
        self.assertEqual(prev,b)

    def test_family_conditions(self):
        f=observations().head(1)
        self.assertEqual(len(candidates(f,'Breakout')),1)
        self.assertTrue(candidates(f,'Pullback').empty)
        self.assertEqual(len(candidates(f.assign(momentum=-4),'Pullback')),1)
        self.assertEqual(len(candidates(f.assign(change20=6),'Momentum')),1)
        self.assertEqual(len(candidates(f.assign(momentum=-1,strength=80),'Reversal')),1)
        self.assertTrue(candidates(f.assign(week_gap=np.nan),'Breakout').empty)

    def test_leader_is_not_reselected_after_a_failed_final_test(self):
        frame=observations()
        end=frame.end.max()
        cut=end-timedelta(days=180)
        # Add more distinct dates since the release check needs 20.
        frame=pd.concat([frame,frame.assign(security='X'+frame.security,day=frame.day+timedelta(days=1),
                            end=frame.end+timedelta(days=1))],ignore_index=True)
        def evaluate(sample):
            test=sample.loc[(sample.day>=cut)&(sample.end<=end)]
            return compete(sample,test,test.iloc[:0],cut,end,CONFIG,[],None)
        a=evaluate(frame)
        flipped=frame.copy()
        flipped.loc[flipped.day>=cut,'net']*=-1
        b=evaluate(flipped)
        self.assertEqual(a['competition'],b['competition'])
        self.assertEqual(a['ai']['conditions'],b['ai']['conditions'])
        self.assertEqual(a['ai']['family'],'Breakout')
        self.assertEqual(a['ai']['status'],'Paper research')
        self.assertEqual(b['ai']['status'],'Withheld')
        self.assertFalse(b['ai']['picks'])

    def test_missing_fold_is_not_a_pass(self):
        ok=dict(trades=33,dates=20,shares=8,mean=.1)
        board=rank_families({'A':[ok,ok,dict(ok,trades=2)],'B':[ok,ok,dict(ok,mean=-.08)]})
        self.assertEqual(board[0]['name'],'B')
        self.assertFalse(board[1]['qualified'])

    def test_drawdown_is_by_exit_date(self):
        d=observations().head(5).copy()
        d['net']=[-1.,2.,-4.,1.,.5]
        d['exited']=[1,2,3,3,4]
        s=analysis(d)
        self.assertEqual(s['drawdown'],3)
        self.assertEqual(s['profit_factor'],.7)
        self.assertEqual(s['breaches'],1)
        self.assertEqual(s['total'],-1.5)
        self.assertIsNone(analysis(d.iloc[0:0])['profit_factor'])

    def test_gap_audit(self):
        close=np.linspace(80.,100.,270)
        d=pd.DataFrame(dict(Open=close,High=close+1,Low=close-1,Close=close,Volume=200000.,
                             Dividends=0.,**{'Stock Splits':0.}),index=pd.bdate_range('2024-01-01',periods=len(close)))
        d.iloc[252,d.columns.get_loc('Open')]=60
        d.iloc[252,d.columns.get_loc('Low')]=59
        d.iloc[252,d.columns.get_loc('Stock Splits')]=2
        book=StrategyBook(20,50000)
        book.record(dict(registered=True,isin='ABC',ticker='ABC.NS',exchange='NSE',name='ABC',symbol='ABC'),d)
        sample=book.series['ABC']
        subset=sample.loc[sample.bar.eq(250)]
        r=dict(zip(COLUMNS,journal(subset)['trades'][0]))
        self.assertEqual(r['Exit'],60)
        self.assertEqual(r['Exit date'],str(d.index[252].date()))
        self.assertIn('Gap below stop',r['Flags'])
        self.assertIn('Split marker',r['Flags'])
        self.assertLess(r['Net R'],-1)

    def test_replay_checks_all_saved_totals(self):
        sample=observations()
        prior=dict(rule=[['slope','>',0.]],cfg=CONFIG,session=str(sample.end.max()),
                   start=str(sample.day.min()),expected=stats(spaced(sample[sample.slope>0],10)))
        result=replay(sample,prior,CONFIG)
        self.assertTrue(result['same'])
        self.assertFalse(replay(sample.iloc[24:],prior,CONFIG)['same'])
        self.assertEqual(replay(sample.iloc[24:],result,CONFIG),result)

    def test_automatic_hours_never_use_withheld_signals(self):
        from services.context import confirm_shortlists
        import time
        lab={'market':{'session':'2026-12-24'},'ai':{'checks':['Hold'],'picks':[{'ticker':'PRIVATE'}]},
             'fixed':[{'ticker':f'S{i}.NS'} for i in range(30)]}
        confirm_shortlists(lab,time.monotonic()+1,lambda t,d:dict(direction='Bullish'))
        self.assertNotIn('PRIVATE',lab['market']['hourly'])
        self.assertEqual(len(lab['market']['hourly']),12)
        confirm_shortlists(lab,time.monotonic()+1,lambda t,d:dict(direction='Unknown'))
        self.assertEqual(len(lab['market']['hourly']),2)
        confirm_shortlists(lab,time.monotonic()-1,lambda t,d:dict(direction='Bullish'))
        self.assertFalse(lab['market']['hourly'])
