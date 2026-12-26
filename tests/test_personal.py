"""Run from the repository root with python -m unittest discover -s tests."""
import unittest
from datetime import date
import numpy as np
import pandas as pd

from services.market_scan import choose_list, load_facts, rank
from screeners.personal import rules, NAMES, YES, NO


def bars():
    s = np.linspace(60.,120.,1300)
    return pd.DataFrame({"Close":s,"High":s+1,"Low":s-1,"Volume":100000.},
                        index=pd.bdate_range(end="2026-12-24", periods=len(s)))


class TestScreens(unittest.TestCase):
    def test_tight(self):
        d = bars()
        d.loc["2026-09-11","Low"] = 80
        self.assertEqual(rules(d,True)[NAMES[0]],"Need cap")
        self.assertEqual(rules(d,True,{"market_cap_cr":3})[NAMES[0]], YES)

    def test_breakout_is_strict_and_needs_confirmation(self):
        d = bars()
        d.loc[d.index[-6],"High"]=122
        d.loc[d.index[-1],["Close","High","Low"]]=[124,125,121]
        d["Volume"]=1_000_000.
        self.assertEqual(rules(d,True)[NAMES[1]],"Need 15m")
        self.assertEqual(rules(d,True,{"close_15m":122})[NAMES[1]], NO)
        self.assertEqual(rules(d,True,{"close_15m":123})[NAMES[1]], YES)
        d.loc[d.index[-3],"High"]=122
        self.assertEqual(rules(d,True,{"close_15m":123})[NAMES[1]], NO)

    def test_range_and_bands(self):
        d = bars()
        d.loc[d.index[-1],["High","Low"]]=[120.1,119.9]
        self.assertEqual(rules(d,True)[NAMES[2]],YES)
        self.assertEqual(rules(d,False)[NAMES[2]],NO)
        self.assertEqual(rules(d,None)[NAMES[2]],"Need group")
        self.assertEqual(rules(d,True,{"market_cap_cr":100})[NAMES[3]],NO)
        self.assertEqual(rules(d,True,{"market_cap_cr":1000})[NAMES[3]],YES)

    def test_boss_cross(self):
        d = bars()
        d[["Close","Low","High"]] = [100.,99.,101.]
        d.loc[d.index[-1],["Close","High","Volume"]]=[150,151,300000]
        self.assertEqual(rules(d,True)[NAMES[4]],YES)
        self.assertEqual(rules(d.tail(400),True)[NAMES[4]],"Need 51 months")
        d.loc[d.index[-1],"Volume"]=100000
        self.assertEqual(rules(d,True)[NAMES[4]],NO)

    def test_high_needs_fundamentals(self):
        d=bars()
        f=dict(fii_q0=12,fii_q1=12,fii_q2=11,eps_y0=4,eps_y1=3,eps_y2=2,eps_y3=1,market_cap_cr=1000)
        self.assertIn("FII",rules(d,True)[NAMES[5]])
        self.assertEqual(rules(d,True,f)[NAMES[5]],YES)
        f["eps_y2"]=3
        self.assertEqual(rules(d,True,f)[NAMES[5]],NO)

    def test_momentum_offsets(self):
        d=bars()
        d.loc[d.index[-5],"Low"]=80
        self.assertEqual(rules(d,True)[NAMES[6]],NO)
        d.loc[d.index[-6],"Low"]=100
        self.assertEqual(rules(d,True)[NAMES[6]],YES)

    def test_dated_supplement(self):
        item=b"ticker,session,fii_q0,eps_y1\nTCS.NS,2026-12-24,15,-1\n"
        self.assertEqual(load_facts(item)[("TCS.NS","2026-12-24")]["eps_y1"],-1)
        with self.assertRaises(ValueError):
            load_facts(item.replace(b"15,",b"101,"))

    def test_dual_listed_and_stale(self):
        r = dict(status="Checked",session="2026-12-24",isin="one",ticker="AA.NS",exchange="NSE",
                 **{NAMES[0]:YES,NAMES[1]:"Need 15m"})
        b = dict(r,ticker="AA.BO",exchange="BSE",**{NAMES[0]:NO,NAMES[1]:YES})
        z = dict(b,isin="two",ticker="AB.BO",session="2026-12-23")
        audit,top=rank([r,b,z],NAMES[:2])
        self.assertEqual(list(top.ticker),["AA.BO"])
        self.assertEqual(int(top["count"].iloc[0]),1)
        self.assertIn("Behind latest session",set(audit.status))
        primary=choose_list(pd.DataFrame([r,b]).assign(series="EQ",symbol="AA"),
                            ["NSE","BSE"],"Cash equity directory",[],True)
        self.assertEqual(primary[0]["ticker"],"AA.NS")


if __name__ == "__main__":
    unittest.main()
