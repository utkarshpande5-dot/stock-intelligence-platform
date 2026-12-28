"""Offline coverage for the fund screen and event boundaries."""
from datetime import date,datetime,timedelta
import unittest
import json
import numpy as np
import pandas as pd
from services.fund_data import HOUSE, parse, previous, vintage
from screeners.fund_swing import FundBook,signals,simulate,update_forward
from screeners.swing import StrategyBook

ID='INE000A01012'
FALL='INE458B01036'
def source(omit=False,change=True,bad=False):
    records=[]
    for d in ('2026-10-31','2026-11-30'):
        for house in HOUSE:
            second=d=='2026-11-30'
            if omit and second and house=='SBICONTRA':
                continue
            q=110 if second and change else 100
            w=2.1 if second else 2.
            raw='INE000A01013' if second and bad and house=='AXISMCF' else ID
            records.extend([(house,house,d,ID,raw,'Equity','Listed shares',q,w),
                            (house,house,d,'other','other','Cash','Cash',0,100.-w)])
    return pd.DataFrame(records,columns='fund_code fund_name month_end isin isin_as_filed asset_group asset_subgroup quantity pct_of_fund'.split()).to_csv(index=False).encode()

def bars(end='2026-12-24',n=400):
    c=np.linspace(120.,220.,n)
    df=pd.DataFrame(dict(Open=c,Close=c,High=c+2,Low=c-2,Volume=900000.),index=pd.bdate_range(end=end,periods=n))
    df.iloc[-1]=[221.,224.,225.,220.,1100000.]
    return df

def stock(code=ID,exchange='NSE'):
    return dict(symbol='ABC',ticker='ABC.'+('NS' if exchange=='NSE' else 'BO'),isin=code,exchange=exchange,name='Example')

class FundTests(unittest.TestCase):
    def test_lag_boundary_including_leap_day(self):
        self.assertEqual(vintage(date(2026,12,19)),date(2026,10,31))
        self.assertEqual(vintage(date(2026,12,20)),date(2026,11,30))
        self.assertEqual(vintage(date(2026,12,29),30),date(2026,10,31))
        self.assertEqual(previous(date(2024,3,31)),date(2024,2,29))
    def test_one_vote_per_house(self):
        p=parse(source())
        self.assertEqual(p['pairs'][date(2026,11,30)][ID]['added'],10)
        self.assertEqual(len(HOUSE),24)
    def test_price_appreciation_alone_is_not_an_addition(self):
        self.assertFalse(parse(source(change=False))['pairs'][date(2026,11,30)])
    def test_unreliable_share_mapping_is_excluded(self):
        self.assertFalse(parse(source(bad=True))['pairs'][date(2026,11,30)])
    def test_missing_scheme_blocks_month(self):
        b=FundBook(parse(source(omit=True)))
        self.assertTrue(b.finish('2026-12-24')['diagnostics'])
        self.assertFalse(b.finish('2026-12-24')['rows'])
    def test_on_time_and_deduplicated(self):
        b=FundBook(parse(source()))
        for venue in ['BSE','NSE']:b.record(stock(exchange=venue),bars())
        current=b.finish('2026-12-24')
        self.assertEqual(len(current['rows']),1)
        self.assertEqual(current['rows'][0]['ticker'],'ABC.NS')
        self.assertEqual(current['rows'][0]['why'],'Signal')
        self.assertEqual(current['metrics']['trades'],0)
        self.assertEqual(current['log'][-1]['state'],'Awaiting open')
        self.assertFalse(b.finish('2026-12-19')['rows'])
        json.dumps(current,allow_nan=False)
    def test_frozen_features(self):
        sample=bars()
        pd.testing.assert_frame_equal(signals(sample.iloc[:-10]),signals(sample).iloc[:-10])
    def test_same_day_forward_only_and_no_rewrite(self):
        b=FundBook(parse(source()))
        b.record(stock(),bars())
        x=b.finish('2026-12-24')
        day=datetime(2026,12,24,19)
        self.assertFalse(update_forward([],'directory','2026-12-24',day+timedelta(days=1),x,b))
        first=update_forward([],'directory','2026-12-24',day,x,b)
        self.assertEqual(len(first[0]['signals']),1)
        self.assertEqual(update_forward(first,'directory','2026-12-24',day,dict(x,rows=[]),b),first)
        extra=bars().iloc[-10:].copy()
        extra.index=pd.bdate_range('2026-12-28',periods=10)
        extra[:]=[224.,225.,226.,223.,1000000.]
        b.record(stock(),pd.concat([bars(),extra]))
        rec=update_forward(first,'directory',str(extra.index[-1].date()),day,dict(x,rows=[]),b)
        self.assertEqual(rec[0]['signals'][0]['state'],'Time')
        self.assertIsNotNone(rec[0]['signals'][0]['net'])
        self.assertEqual(first[0]['signals'][0]['state'],'Awaiting open')
    def test_gap_cost_stress(self):
        p=bars()
        m=signals(p)
        p.iloc[-9]=[80.,83.,85.,79.,1000000.]
        r,_=simulate(p,m,len(p)-11,{})
        self.assertTrue(r['gap_below_stop'])
        self.assertLess(r['net'],-1)
        self.assertLess(r['stress'],r['net'])
    def test_demerger_crossing_horizon(self):
        p=bars()
        p.loc['2026-10-08':,['Open','High','Low','Close']]*=.10
        b=StrategyBook(20,50000)
        b.record(stock(FALL),p)
        dt=date(2026,10,8)
        self.assertEqual(b.errors,0)
        self.assertTrue((b.series[FALL].end<dt).all())
        self.assertFalse(b.latest)
        self.assertEqual(len(b.actions),1)
        c=StrategyBook(20,50000)
        c.record(stock(),p)
        self.assertLess(c.series[ID].net.min(),-1)
    def test_restarts_after_event(self):
        p=bars(end='2027-11-30',n=660)
        b=StrategyBook(20,50000)
        b.record(stock(FALL),p)
        self.assertTrue(b.latest)
        f=b.series[FALL]
        self.assertFalse(((f.day<date(2026,10,8))&(f.end>=date(2026,10,8))).any())
        self.assertTrue(f.bar.is_monotonic_increasing)
    def test_controls_do_not_use_later_membership(self):
        p=bars('2027-01-19',420)
        # Ensure a daily trigger every other day both before and after the first disclosure.
        p.High=p.Close+.01
        p.iloc[-1]=p.iloc[-2]
        b=FundBook(parse(source()))
        b.record(stock(),p)
        self.assertEqual(b.finish('2026-12-18')['controls']['price_after_first']['trades'],0)
        result=b.finish('2027-01-19')
        self.assertEqual(result['controls']['first_liquid']['trades'],1)
        self.assertGreaterEqual(result['controls']['price_after_first']['trades'],1)
        self.assertGreaterEqual(min(x['signal'] for x in result['log']),'2026-12-20')

    def test_forward_review_concentration_and_stress(self):
        from screeners.fund_swing import forward_review
        self.assertFalse(forward_review([])['passed'])
        # Counterexample with 5 strong trades and 35 losers.
        rows=[dict(month=str(i%8),signal=str(i),isin=str(i),net=1,stress=.9) for i in range(40)]
        self.assertTrue(forward_review(rows)['passed'])
        self.assertFalse(forward_review([dict(x,stress=-1) for x in rows])['passed'])
        a=forward_review([dict(x,net=2 if x['month']=='0' else -.1) for x in rows])
        self.assertFalse(a['passed'])
        self.assertFalse(a['checks'][4][1])
