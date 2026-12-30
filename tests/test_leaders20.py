"""Offline tests. All constructed prices are fixtures, never performance claims."""
from datetime import date
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from services import saved_scan
from services.leader_scan import LeadersBook
from screeners.leaders import dense,levels,frame_at,shortlist,snapshots,learning_sample,FIELDS
from screeners.portfolio import simulate,CAPITAL

ROOT=Path(__file__).resolve().parents[1]


def fixture(n=561):
    rng=np.random.default_rng(202)
    m=dense(pd.bdate_range('2022-01-03',periods=n),[f'INE{i:04d}01' for i in range(65)])
    c=200*np.exp(np.cumsum(rng.normal(.0009,.009,(n,65)),0))
    m['prices'][:]=np.array([c,c+1,c-1,c,c*3000])
    m['ordinary'][:]=True
    return m


def orders(n=6):
    m=dense(pd.bdate_range('2026-01-02',periods=n),list('abcdefghijkl'))
    m['prices'][:]=np.array([100,102,99,100,1000000])[:,None,None]
    m.update(sym=np.tile(np.arange(12),(n,1)),symbols=m['names'],changes={})
    plan=dict(t=0,breadth=.6,score=np.arange(12)[::-1],close=np.full(12,100.),distance=np.full(12,10.),
              allowed=np.ones(12,dtype=bool),col=np.arange(12))
    return m,plan


def observation(m):
    b=LeadersBook()
    for j,k in enumerate(m['names']):
        item=dict(isin=k+'000',ticker='AB'+str(j)+'.NS',symbol='AB'+str(j),series='EQ',exchange='NSE',name='ABC')
        b.observe(item,pd.DataFrame(m['prices'][:,:,j].T,index=m['days'],columns=FIELDS))
    return b


class Ranking(unittest.TestCase):
    def test_change_future_only(self):
        m=fixture()
        old=[v for v in snapshots(m) if v['t']<506][-1]
        self.assertGreaterEqual(old['trained'],20)
        self.assertLessEqual(old['through'],old['t'])
        m['prices'][:,old['t']+1:]=np.nan
        new=list(snapshots(m))[-1]
        np.testing.assert_allclose(old['score'],new['score'])
        np.testing.assert_allclose(old['weights'],new['weights'])

    def test_locked_missing_and_label(self):
        m=fixture()
        m['prices'][3,200,0]=np.nan
        m['reset'][250,1]=True
        m['prices'][1,299,2]=m['prices'][2,299,2]
        f=frame_at(m,300)
        self.assertNotIn(0,f['col'])
        self.assertNotIn(1,f['col'])
        self.assertNotIn(2,f['col'][f['allowed']])
        self.assertIsNone(learning_sample(m,f,319))
        self.assertEqual(learning_sample(m,f,320)[-1],320)
        self.assertEqual(shortlist(dict(f,breadth=.40),key='mom'),[])

    def test_sector_and_manual_runs(self):
        m=fixture(560)
        b=observation(m)
        d=str(m['days'][-1].date())
        mapping={k+'000':'Industry' for k in m['names']}
        args=(d,'directory',True,[],(mapping,['fixture']))
        r=b.finish(*args,{})
        self.assertEqual(r['venues']['NSE']['problems'],[])
        self.assertEqual(len(r['venues']['NSE']['sectors']),1)
        orig=json.loads(json.dumps(r['journal'],allow_nan=False))
        self.assertEqual(b.finish(*args,orig)['journal'],orig)
        self.assertEqual(b.finish(d,'directory',False,[],None,orig)['journal'],orig)
        self.assertEqual(b.finish(d,'starter',True,[],None,orig)['journal'],orig)
        self.assertEqual(b.finish(d,'directory',True,['partial'],None,{})['journal'],{})
        self.assertTrue(r['journal']['NSE']['weeks'])

    def test_portfolio_ledger(self):
        data=json.loads((ROOT/'services/leader_archive.json').read_text())
        for sample in data.values():
            for k,a in sample['results'].items():
                rows=pd.read_csv(io.StringIO(sample['ledger'][k]))
                self.assertEqual(len(rows),a['trades'])
                self.assertLess(abs(CAPITAL+rows.pnl.sum()-a['final']),.1)
                self.assertTrue((rows.signal<rows.entry_day).all())
                self.assertTrue((rows.entry_day<=rows.exit_day).all())
                self.assertTrue((pd.to_datetime(rows.signal).dt.weekday==4).all())


class Execution(unittest.TestCase):
    def test_stop_first_and_gap(self):
        m,f=orders()
        m['prices'][1:3,1,0]=[135,80]
        m['prices'][:4,2,1]=[60,62,58,61]
        m['prices'][1,1,2]=135
        m['prices'][:4,1,3]=[106,110,105,106]
        path,ledger,issues=simulate(m,[f],m['days'][0],m['days'][-1])
        results={r['symbol']:r for r in ledger}
        self.assertEqual(results['a']['net_r'],-1)
        self.assertEqual(results['b']['exit'],60)
        self.assertEqual(results['c']['net_r'],2)
        self.assertNotIn('d',results)
        self.assertEqual(issues['Skipped open'],1)
        self.assertLessEqual(max(p[2] for p in path),10)
        self.assertAlmostEqual(path[-1][1],CAPITAL+sum(r['pnl'] for r in ledger),places=2)

    def test_book_survives_reordering(self):
        m,f=orders()
        def at(t,a):
            return simulate(m,[f],m['days'][t],m['days'][t],account=a)
        a=at(0,{})
        self.assertEqual(len(a['pending']),10)
        self.assertEqual(a['cash'],CAPITAL)
        m['names']=m['names'][::-1]
        m['prices']=m['prices'][:,:,::-1]
        b=at(1,json.loads(json.dumps(a,allow_nan=False)))
        self.assertEqual(set(b['positions']),set('abcdefghij'))
        self.assertGreaterEqual(b['cash'],0)
        self.assertFalse(b['trades'])
        with self.assertRaises(ValueError):
            at(1,b)
        m['prices'][3,2,-1]=np.nan
        with self.assertRaises(ValueError):
            at(2,b)

    def test_split_and_delayed(self):
        m,f=orders()
        m['changes'][(2,0)]=2.
        m['prices'][:4,2:,0]/=2
        m['prices'][:4,2,1]=80
        m['prices'][:4,3,1]=[60,62,58,60]
        path,ledger,issues=simulate(m,[f],m['days'][0],m['days'][-1])
        results={r['symbol']:r for r in ledger}
        self.assertEqual(results['a']['adjustment'],2.)
        self.assertEqual(results['a']['net_r'],results['c']['net_r'])
        self.assertEqual(results['b']['reason'],'Delayed exit')
        self.assertEqual(results['b']['exit'],60.)

    def test_zero_trades(self):
        m,f=orders()
        f['breadth']=0.4
        path,ledger,_=simulate(m,[f],m['days'][0],m['days'][-1])
        self.assertEqual(ledger,[])
        self.assertEqual(path[-1][1],CAPITAL)


class Screens(unittest.TestCase):
    def test_workspace(self):
        m=fixture(560)
        d=str(m['days'][-1].date())
        doc=dict(format=1,rows=[{}],session=d,scope='Cash equity directory',price=20,volume=50000,
                 requested=1,started=d,trigger='Scheduled',reason='',
                 leaders=observation(m).finish(d,'directory',True,[],None,{}))
        secret='only for the automated offline test'
        with TemporaryDirectory() as tmp,patch.object(saved_scan,'FILE',Path(tmp)/'report'):
            saved_scan.FILE.write_bytes(saved_scan.pack(doc,secret))
            at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
            self.assertFalse(at.exception)
            menu=at.sidebar.selectbox[0].options
            self.assertNotIn('Market scanner · 7 rules',menu)
            self.assertNotIn('Daily report',menu)
            self.assertIn('Portfolio tests',menu)
            for view in at.radio[0].options:
                at.radio[0].set_value(view).run()
                self.assertFalse(at.exception)
            at.sidebar.selectbox[0].select('Quant rankings').run()
            at.text_input[0].set_value(secret)
            at.button[0].click().run()
            self.assertFalse(at.exception)
            self.assertTrue(any('Breadth' in i.value for i in at.caption))
            at.sidebar.selectbox[0].select('Forward results').run()
            self.assertFalse(at.exception)
            self.assertTrue(len(at.dataframe))
            at.sidebar.selectbox[0].select('Portfolio tests').run()
            at.sidebar.selectbox[0].select('Quant rankings').run()
            self.assertEqual(at.text_input[0].label,'Report password')
