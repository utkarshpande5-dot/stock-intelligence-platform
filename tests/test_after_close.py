"""Functional checks of the scanner, storage and exclusions. No network."""
from datetime import datetime
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
import pandas as pd
from cryptography.fernet import InvalidToken
import app
from after_close import build
from services.market_scan import SAMPLE,rank
from services.saved_scan import publish,unpack,pack

def directory():
    return pd.DataFrame([dict(ticker=t,exchange="NSE" if t.endswith(".NS") else "BSE",
                              isin=t[:-3], symbol=t[:-3], name=t[:-3],series="EQ",code="1",member=True)
                         for t in SAMPLE])

def mock(item, today, cutoff, price, volume, facts, names, *args):
    short=item["ticker"]=="RELIANCE.BO"
    row=dict(item,session="2026-12-24",days=1 if short else 500,close=100.,
             status="Short history · need 200" if short else "Checked",count=0,
             evaluated=0,matched_screeners="",sources="",detail="")
    if not short:
        row.update({name: "No" for name in names})
        if item["ticker"]=="ICICIBANK.NS":
            row["Narrow range"]="Match"
    return row

class ReportTests(unittest.TestCase):
    def make(self,scheduled=False,scope="starter",choice=""):
        return build(datetime(2026,12,26,18,tzinfo=app.IST),scheduled,scope,directory(),choice,checker=mock,pause=0)

    def test_weekend(self):
        self.assertIsNone(self.make(scheduled=True))
        r=self.make()
        self.assertEqual(r["session"],"2026-12-24")
        self.assertEqual(r["screenable"],9)
        self.assertEqual(rank(r["rows"],r["rules"])[1].ticker.tolist(),["ICICIBANK.NS"])

    def test_same_day(self):
        r=build(datetime(2026,12,24,18,tzinfo=app.IST),True,"starter",directory(),checker=mock,pause=0)
        self.assertEqual(r["requested"],10)
        self.assertEqual(r["trigger"],"Scheduled")

    def test_scope(self):
        self.assertEqual(self.make(scope="watchlist",choice="TCS.NS,TCS.BO")["requested"],2)
        self.assertEqual(self.make(scope="directory")["requested"],10)
        with self.assertRaises(ValueError):
            self.make(scope="watchlist",choice="NO_SUCH_LISTING.NS")

    def test_storage(self):
        doc=self.make()
        secret=secrets.token_urlsafe(30)
        with TemporaryDirectory() as folder:
            path=Path(folder)/"latest.scan"
            self.assertTrue(publish(doc,secret,path))
            self.assertEqual(doc,unpack(path.read_bytes(),secret))
            with self.assertRaises(InvalidToken):
                unpack(path.read_bytes(),secrets.token_urlsafe(30))
            self.assertFalse(publish(dict(doc,session="2026-12-23"),secret,path))
            self.assertFalse(publish(dict(doc,screenable=0),secret,path))
            self.assertEqual(doc,unpack(path.read_bytes(),secret))

    def test_missing_password(self):
        with self.assertRaises(ValueError):
            pack(self.make(),"")


if __name__=="__main__":
    unittest.main()
