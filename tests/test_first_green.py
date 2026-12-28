"""Offline verification of paper methods and fail-closed disclosure handling."""
import json
import unittest
from hashlib import sha256
import pandas as pd
import numpy as np

from screeners.first_green import Study,trend,evaluate,results,patterns
from services.disclosures import Deals,NONE,UNKNOWN,FOUND,FEEDS,valid_days,payload

stock={'symbol':'TEST','ticker':'TEST.NS','isin':'INE123401000','exchange':'NSE'}

def history(size=140):
    dates=pd.bdate_range('2025-03-03',periods=size)
    t=pd.DataFrame(dict(Open=100.,Close=100.,High=101.,Low=99.,Volume=125000.),index=dates)
    for i,(o,c,v) in enumerate([(100.,99.,200000.),(99.,98.,150000.),(98.,97.,100000.),(96.,96.8,70000.)]):
        t.iloc[i+101]=[o,c,max(o,c)+.2,min(o,c)-.2,v]
    return t

def newstudy(t):
    days=t.index.strftime('%Y-%m-%d').tolist()
    d=Deals(days,set(days),days[0],days[-1],'fixture')
    d.loaded={x[:7]:1 for x in days}
    return Study(d,{},days[0])

class Green(unittest.TestCase):
    def setUp(self):
        self.b=history()
        self.s=newstudy(self.b)
        self.when=self.s.feed.days[104]
    def setup_row(self):
        return next(r for r in self.s.inspect(stock,self.b) if r['signal']==self.when)
    def test_green_below_last_close_counts(self):
        r=self.setup_row()
        self.assertTrue(r['clear'] and r['volume'] and r['reversal'])
        self.assertFalse(r['above_close'])
        self.assertEqual(r['entry_day'],self.s.feed.days[105])
        self.assertEqual(r['deal'],NONE)
    def test_not_green(self):
        self.b.iloc[104,0]=96.8
        self.assertFalse(len(patterns(self.b)[0]))
    def test_flat_volume_fails(self):
        self.b.iloc[102,4]=100000
        r=self.setup_row()
        self.assertTrue(r['reversal'])
        self.assertFalse(r['volume'] or r['clear'])
    def test_cross_exchange_veto_and_controls(self):
        for k in ['BSE block','BSE bulk','NSE block','NSE bulk']:
            self.s.feed.isins[stock['isin']][self.when]={k}
            t=self.setup_row()
            self.assertEqual(t['deal'],FOUND)
            self.assertTrue(t['volume'])
            self.assertFalse(t['clear'])
            self.assertEqual(results([t])['veto']['trades'],1)
    def test_outside_window_does_not_disqualify(self):
        self.s.feed.isins[stock['isin']][self.s.feed.days[100]]={'NSE block'}
        self.assertTrue(self.setup_row()['clear'])
    def test_ambiguous_symbol(self):
        self.s.feed.aliases['TEST'][self.when]={('OTHER','BSE block')}
        self.assertEqual(self.setup_row()['deal'],UNKNOWN)
    def test_missing_data_and_stale_report(self):
        self.s.feed.ok.remove(self.s.feed.days[101])
        r=self.setup_row()
        self.assertFalse(r['clear'] or r['volume'] or r['covered'])
        self.assertEqual(r['deal'],UNKNOWN)
        self.s.feed=None
        r=self.setup_row()
        self.assertFalse(r['clear'])
    def test_quarantine(self):
        dt='2025-05-12'
        record={'start':dt,'end':dt,'status':'ok','receipt':'valid','reason':'1 side. 0 rejected source rows',
                'checked_at':dt+'T14:10:00+00:00'}
        d={'feeds':{k:{'windows':{'1':record.copy()}} for k in (*FEEDS,'NSE-EOD','BSE-EOD')}}
        self.assertIn(dt,valid_days(d,dt,dt)[1])
        d['quarantine']=[{'retained_days':[{'date':dt}]}]
        self.assertNotIn(dt,valid_days(d,dt,dt)[1])
        d['quarantine']=[]
        d['feeds']['BSE-BLOCK']['windows']['1']['checked_at']=dt+'T08:00:00+00:00'
        self.assertNotIn(dt,valid_days(d,dt,dt)[1])
    def test_bad_download(self):
        data=b'[1]'
        name='/assets/a.'+sha256(data).hexdigest()[:16]+'.json'
        self.assertEqual(payload(name,data),[1])
        with self.assertRaises(ValueError):payload(name,b'[]')
    def test_event_and_incomplete_windows(self):
        r=next(x for x in self.s.inspect(stock,self.b,[self.s.feed.days[107]]) if x['signal']==self.when)
        self.assertIsNone(r['net'])
        self.assertEqual(r['outcome'],'Corporate action')
        self.b=self.b.iloc[:105]
        signal=self.setup_row()
        self.assertTrue(signal['clear'])
        self.assertIsNone(signal['net'])
        self.assertEqual(signal['outcome'],'Waiting for open')
    def test_valid_json(self):
        self.s.record(stock,self.b)
        r=self.s.finish(self.s.feed.last)
        self.assertEqual(r['exchanges']['NSE']['table']['clear']['trades'],1)
        self.assertEqual(json.loads(json.dumps(r,allow_nan=False)),r)

class Formula(unittest.TestCase):
    def setUp(self):
        self.b=history(200)
        self.b.iloc[110]=[101.,110.,111.,100.,110000.]
        self.prices=[np.full(80,f,dtype=float) for f in [100,100,101,99]]
        self.dates=[str(d.date()) for d in pd.bdate_range('2025-07-01',periods=80)]
    def test_no_future_values_or_archive_needed(self):
        fast,slow,state,cross=trend(self.b)
        self.assertTrue(cross[110] and state[110])
        self.assertAlmostEqual(fast[110],fast[109]+2/9*(110-fast[109]))
        self.assertAlmostEqual(slow[110],slow[109]+2/33*(110-slow[109]))
        self.assertFalse(cross[:96].any())
        self.assertFalse(trend(self.b,[60])[3][110])
        s=Study(None,{},'2025-01-01')
        r=next(x for x in s.inspect(stock,self.b[:111]) if x['formula'])
        self.assertEqual(r['signal'],str(self.b.index[110].date()))
        self.assertFalse(r['covered'])
        h=results(s.inspect(stock,self.b))
        self.assertEqual(h['all_cross']['trades'],1)
        self.assertEqual(h['formula']['trades'],0)
        self.assertEqual(h['pair10']['trades'],1)
        self.assertEqual(h['pair63']['trades'],h['pair10']['trades'])
    def test_stop_before_target_inside_bar(self):
        self.prices[2][1]=120
        self.prices[3][1]=80
        r=evaluate(self.prices,self.dates,0,2.)
        self.assertEqual(r['net'],-1.)
        self.assertLess(r['stress'],r['net'])
        self.prices[3][1]=99
        self.assertEqual(evaluate(self.prices,self.dates,0,2.)['net'],2.)
    def test_gap_down(self):
        self.prices[0][2]=90
        self.prices[3][2]=89
        r=evaluate(self.prices,self.dates,0,2.)
        self.assertEqual(r['outcome'],'Gap stop')
        self.assertEqual(r['exit'],90)
        self.assertLess(r['net'],-1)
    def test_trend_exit_next_open(self):
        self.prices[2][1]=160
        up=np.ones(80,dtype=bool)
        up[2]=False
        r=evaluate(self.prices,self.dates,0,2.,ride=up)
        self.assertIsNone(r['target'])
        self.assertEqual(r['outcome'],'Trend exit')
        self.assertEqual(r['exit_day'],self.dates[3])
        up[2]=True
        self.assertEqual(evaluate(self.prices,self.dates,0,2.,ride=up)['exit_day'],self.dates[63])
