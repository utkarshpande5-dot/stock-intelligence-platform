import json
import unittest
from datetime import date
import numpy as np
import pandas as pd

from screeners.first_green import Study
from screeners.multifactor import features, FactorAudit, summarize, missing_dates
from services.disclosures import Deals


class TestFactors(unittest.TestCase):
    def setUp(self):
        self.c = np.linspace(100,175,350)+np.sin(np.arange(350))
        self.v = np.full(len(self.c),100000.)
        self.days = [str(d.date()) for d in pd.bdate_range('2024-01-01',periods=len(self.c))]
        self.feed = Deals(self.days,set(),self.days[0],self.days[-1],"fixture")

    def test_features_only_use_completed_bars(self):
        a = features(self.c,self.v,252)
        self.assertTrue(a["passed"])
        self.assertEqual(a["volume"],1.)
        self.assertAlmostEqual(a["sma200"],self.c[53:253].mean(),places=4)
        self.c[253:]=0
        self.v[253:]=0
        self.assertEqual(a,features(self.c,self.v,252))
        self.v[252]=99999.
        self.assertFalse(features(self.c,self.v,252)["passed"])

    def test_score_and_reset(self):
        self.assertIsNone(features(self.c,self.v,251))
        self.assertIsNone(features(self.c,self.v,252,last_break=1))
        self.assertTrue(features(self.c,self.v,253,last_break=1)["passed"])
        self.assertIsNone(features(np.ones(350),self.v,252))
        self.assertFalse(features(self.c[::-1], self.v,252)["passed"])
        x=self.c[:253]
        correct=((x[252]/x[126]+x[252]/x[0])/2-1)/(pd.Series(np.log(x)).diff().std()*np.sqrt(252))
        self.assertAlmostEqual(features(self.c,self.v,252)["momentum"],correct,places=5)

    def test_gap_inside_window(self):
        shortened=self.days[:276]+self.days[277:]
        self.assertEqual(missing_dates(self.feed,shortened,270,10),[self.days[276]])
        self.assertEqual(missing_dates(self.feed,shortened,250,10),[])
        self.assertEqual(missing_dates(None,shortened,270,10),[])

    def test_reconcile_and_pending(self):
        self.c[250:260]-=np.arange(10)*2
        df=pd.DataFrame(dict(Open=self.c,Close=self.c,High=self.c+1,Low=self.c-1,Volume=self.v),
                        index=pd.to_datetime(self.days))
        item=dict(symbol="TEST",ticker="TEST.NS",exchange="NSE",isin="INE000001010")
        for length in (280,350):
            bars=df.iloc[:length]
            session=self.days[length-1]
            s=Study(self.feed,{},self.days[248])
            s.record(item,bars)
            a=FactorAudit(self.feed)
            a.record(item,bars,s.records)
            comp=s.finish(session)
            report=a.finish(session,comp)
            self.assertEqual(json.loads(json.dumps(report,allow_nan=False)), report)
            z=report["exchanges"]["NSE"]
            self.assertGreater(z["total"],0)
            self.assertEqual(z["all"]["n"],int(length==350))
            self.assertEqual(z["all"]["n"],comp["exchanges"]["NSE"]["table"]["pair10"]["trades"])
            self.assertEqual(z["available"]["n"],z["selected"]["n"]+z["excluded"]["n"])
            comp["exchanges"]["NSE"]["table"]["pair63"]["trades"]+=1
            self.assertIn('error',a.finish(session,comp)['exchanges']['NSE'])

    def test_concentration(self):
        entries=[dict(signal="2025-12-04",isin="TEST",short=-1,long=-1,stress=-1.1)]*99
        self.assertIsNone(summarize(entries)["trimmed"])
        r = summarize(entries+[dict(entries[0],long=120)])
        self.assertEqual(r['median'],-1)
        self.assertEqual(r['trimmed'],-1)
        self.assertGreater(r['mean'],0)
        self.assertEqual(r['dates'],1)
