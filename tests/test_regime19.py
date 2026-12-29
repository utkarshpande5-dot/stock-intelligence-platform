"""Offline checks for exchange repairs, market breadth and the forward log."""
from datetime import date
from io import BytesIO
import json
from pathlib import Path
import unittest
from zipfile import ZipFile

import numpy as np
import pandas as pd

from screeners.first_green import Study
from screeners.multifactor import FactorAudit
from screeners.regime import Breadth, division, forward, label
from screeners.regime_report import finish
from services.disclosures import Deals
from services.session_repair import Repair, expected, read_close

ITEM = dict(isin='INE123401000',symbol='TEST',code='101',exchange='NSE',ticker='TEST.NS')
DAY = '2026-02-01'
HEADER = ('TradDt,Src,Sgmt,ISIN,FinInstrmTp,SsnId,TckrSymb,FinInstrmId,'
          'OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol,PrvsClsgPric\n')
ROW = DAY+',NSE,CM,INE123401000,STK,F1,TEST,101,100,110,95,105,56000,100\n'

def fixture(url):
    return (HEADER+ROW.replace('NSE','BSE' if 'BSE' in url else 'NSE')).encode()

def series(days, prices):
    return pd.DataFrame(dict(Open=prices,Close=prices,High=prices+1.,Low=prices-1.,
                             Volume=80000.,Dividends=0.,**{'Stock Splits':0.}),index=days)

class Official(unittest.TestCase):
    def setUp(self):
        self.r=Repair(date(2026,2,3),reader=fixture)
        self.b=series(pd.to_datetime(['2026-01-30','2026-02-02']),np.array([100.,104.]))

    def test_zipped_and_plain(self):
        raw=BytesIO()
        with ZipFile(raw,'w') as z:
            z.writestr('prices.csv',fixture('NSE'))
        self.assertEqual(read_close(raw.getvalue(),'NSE',DAY),read_close(fixture('NSE'),'NSE',DAY))
        with self.assertRaises(ValueError):
            read_close(fixture('NSE'),'BSE',DAY)
        with self.assertRaises(ValueError):
            read_close(fixture('NSE'),'NSE','2026-02-02')

    def test_unreliable_files(self):
        for raw in [b'',(HEADER+ROW+ROW).encode(),fixture('NSE').replace(b'110',b'NaN'),
                    fixture('NSE').replace(b',105,',b',190,'),fixture('NSE').replace(b',F1,',b',F2,')]:
            with self.assertRaises(ValueError):
                read_close(raw,'NSE',DAY)
        repair=Repair(date(2026,2,3), reader=lambda url:b'')
        self.assertIs(repair.apply(ITEM,self.b),self.b)
        self.assertTrue(all(row.get('unavailable') for row in repair.summary()))

    def test_only_missing_and_supported(self):
        filled=self.r.apply(ITEM,self.b)
        self.assertEqual(len(filled),3)
        self.assertEqual(filled.loc[DAY,'Volume'],56000)
        self.assertEqual(filled.loc[DAY,'Close'],105)
        pd.testing.assert_frame_equal(filled.loc[self.b.index],self.b)
        filled.loc[DAY,'Close']=107
        self.assertIs(self.r.apply(ITEM,filled),filled)
        self.assertEqual(filled.loc[DAY,'Close'],107)
        self.assertFalse(expected(date(2026,2,1)))
        self.assertEqual(self.r.apply(ITEM,self.b.iloc[:1]).shape[0],1)
        self.assertEqual(self.r.summary()[0]['restored'],1)

    def test_identity_and_previous_price(self):
        bse=dict(ITEM,exchange='BSE')
        self.assertEqual(len(self.r.apply(bse,self.b)),3)
        for bad in (dict(bse,code='000'),dict(ITEM,symbol='OTHER'),dict(ITEM,isin='OTHER')):
            self.assertEqual(len(self.r.apply(bad,self.b)),2)
        self.b.iloc[0,1]=200.
        self.assertIs(self.r.apply(ITEM,self.b),self.b)
        self.b.iloc[0,1]=100.
        self.b.index=pd.to_datetime(['2026-01-29','2026-02-02'])
        self.assertIs(self.r.apply(ITEM,self.b),self.b)

class Research(unittest.TestCase):
    def test_label_boundaries(self):
        self.assertEqual([label(i,50) for i in [20,21,29,30]],['Bearish','Sideways','Sideways','Bullish'])
        self.assertEqual(label(49,49),'Unknown')

    def test_breadth_only_through_close(self):
        days=pd.bdate_range('2023-01-02',periods=230)
        prices=100.+np.arange(len(days))
        b=series(days,prices)
        snap=Breadth('2023-01-01')
        snap.add(ITEM,b)
        snap.add(ITEM,b)
        day=str(days[205].date())
        self.assertEqual(snap.snapshot('NSE',day)['names'],1)
        self.assertEqual(snap.snapshot('BSE',day)['names'],0)
        b.iloc[206:,1]=20.
        repeat=Breadth('2023-01-01')
        repeat.add(ITEM,b)
        self.assertEqual(snap.snapshot('NSE',day),repeat.snapshot('NSE',day))
        self.assertNotEqual(snap.snapshot('NSE',str(days[-1].date())),repeat.snapshot('NSE',str(days[-1].date())))
        changed=Breadth('2023-01-01')
        changed.add(ITEM,b,[str(days[200].date())])
        self.assertEqual(changed.snapshot('NSE',day)['names'],0)

    def test_missing_session_in_signal_and_features(self):
        dates=pd.bdate_range(end='2026-04-08',periods=300)
        b=series(dates,100.+np.arange(len(dates)))
        snap=Breadth('2025-01-01')
        snap.add(ITEM,b)
        self.assertEqual(snap.snapshot('NSE','2026-04-08')['names'],0)
        r=dict(ITEM,formula=True,signal='2026-04-08',close=399.,net=None,outcome='Waiting for open',
               ride=dict(net=None,outcome='Waiting for open'))
        a=FactorAudit(None)
        a._add(ITEM,b,[r],())
        self.assertIsNone(a.data['NSE'][0]['passed'])

    def test_vedanta_window_and_normal_gap(self):
        dates=pd.bdate_range('2025-09-01','2026-07-24').union(pd.to_datetime([DAY]))
        c=np.full(len(dates),100.)
        c[dates.get_loc('2026-04-07'):]=105.
        c[dates.get_loc('2026-04-30'):]=40.
        b=series(dates,c)
        study=Study(None,{},'2026-04-01')
        def first(item):
            return next(r for r in study.inspect(item,b) if r['signal']=='2026-04-07')['ride']
        problem=first(dict(ITEM,isin='INE205A01025',ticker='VEDL.NS'))
        self.assertEqual(problem['outcome'],'Corporate action')
        self.assertIsNone(problem['net'])
        self.assertEqual(first(ITEM)['outcome'],'Gap stop')
        self.assertLess(first(ITEM)['net'],-10)

    def test_unclassified_and_bearish(self):
        sample=[dict(regime=q,long=x,short=0.,stress=x-.1,isin=q,signal=DAY)
                for q,x in [('Bullish',2.),('Bearish',-1.),('Unknown',20.)]]
        g=division(sample)
        self.assertEqual(g['before']['mean'],.5)
        self.assertEqual(g['kept']['mean'],2.)
        self.assertEqual(g['groups']['Unknown']['n'],1)

    def test_archive_consistency(self):
        path=Path(__file__).resolve().parents[1]/'services/regime_archive.json'
        data=json.loads(path.read_text())
        for ex,studies in data.items():
            for name,z in studies.items():
                if name=='Gap test':
                    self.assertGreater(z['gaps'],studies['One year']['gaps'])
                    continue
                for kind in ('all','filtered'):
                    table=z[kind]
                    self.assertEqual(sum(p['n'] for p in table['periods']),table['before']['n'])
                    self.assertEqual(table['before']['n']-table['kept']['n'],table['groups']['Bearish']['n'])
                    self.assertLessEqual(table['before']['last'],z['end'])
                    self.assertEqual(table['groups']['Unknown']['n'],0)
        self.assertLess(data['NSE']['Earlier']['session'],data['NSE']['History']['start'])

class Prospective(unittest.TestCase):
    def setUp(self):
        self.s=Breadth('2026-01-01')
        self.s.cells['NSE'][DAY]=[30,50]
        self.f=FactorAudit(Deals([DAY],set(),DAY,DAY,'test'))
        self.r=dict(ITEM,signal=DAY,close=100.,passed=True,momentum=.8,volume=1.,atr=2.,
                    sma200=90.,state='Waiting for open',long=None)
        self.f.data['NSE']=[self.r]

    def test_no_backfill_or_duplicates(self):
        record=lambda old,day,scheduled,usable:forward(old,'directory',day,scheduled,self.s,self.f,usable)
        self.assertEqual(record([],DAY,False,True),[])
        self.assertEqual(record([],DAY,True,False),[])
        self.assertEqual(record([],'2026-02-02',True,True),[])
        log=record([],DAY,True,True)
        self.assertEqual(len(log),1)
        self.s.cells['NSE'][DAY]=[1,50]
        self.assertEqual(record(log,DAY,True,True),log)
        self.r.update(long=2.,short=1.,stress=1.9,atr=2.1)
        self.assertEqual(record(log,'2026-05-14',True,True)[0]['status'],'Inputs revised')
        self.r.update(atr=2.)
        closed=record(log,'2026-05-14',True,True)
        self.assertEqual(closed[0]['long'],2.)
        self.assertEqual(closed[0]['regime'],'Bullish')
        self.r.update(long=3.)
        self.assertEqual(record(closed,'2026-05-15',True,True),closed)
        self.assertEqual(record(closed,'2027-06-15',True,True),[])

    def test_health_and_saved_output(self):
        multi=dict(calendar=True,exchanges=dict(NSE={},BSE={}))
        def run(reason,scope='directory'):
            return finish(self.s,self.f,multi,None,[],scope,DAY,True,reason)
        self.assertEqual(run(['Partial'])['log'],[])
        self.assertEqual(run([],'starter')['log'],[])
        result=run([])
        self.assertEqual(result['exchanges']['NSE']['forward']['count'],1)
        self.assertEqual(json.loads(json.dumps(result,allow_nan=False)),result)
        multi['calendar']=False
        self.assertEqual(run([])['log'],[])

    def test_unseen_trade_matures_independently_of_rolling_start(self):
        from screeners.regime import FollowUp
        days=pd.bdate_range('2024-02-01',periods=363)
        closes=np.linspace(100.,175.,len(days))+np.sin(np.arange(len(days)))
        closes[282:292]-=np.arange(10)*2.
        bars=series(days,closes)
        calendar=days.strftime('%Y-%m-%d').tolist()
        feed=Deals(calendar,set(),calendar[0],calendar[-1],'offline')
        signal=next(x['signal'] for x in Study(feed,{},calendar[280]).inspect(ITEM,bars) if x['ride'])
        sample=bars.loc[:signal]
        log=Study(feed,{},signal).inspect(ITEM,sample)
        audit=FactorAudit(feed)
        audit._add(ITEM,sample,log,())
        snap=Breadth(calendar[0])
        snap.cells['NSE'][signal]=[33,50]
        locked=forward([],'directory',signal,True,snap,audit,True)
        self.assertEqual(len(locked),1)
        replay=FollowUp(locked,'directory',feed)
        replay.observe(ITEM,bars)
        scored=forward(locked,'directory',calendar[-1],False,snap,FactorAudit(feed),True,replay)
        self.assertEqual(scored[0]['status'],'Completed')
        self.assertEqual(scored[0]['regime'],'Bullish')
        self.assertNotIn('long',locked[0])
