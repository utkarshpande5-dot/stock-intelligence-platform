"""Directory and status checks after removing the seven-rule scanner."""
from datetime import date,datetime
from io import BytesIO
import unittest

import pandas as pd

import app
from after_close import build
from services.market_scan import parse_master,choose_list,check


class Directory(unittest.TestCase):
    def setUp(self):
        self.day=date(2026,12,29)
        self.data=parse_master(BytesIO(
           b'EXCH_ID,SEGMENT,INSTRUMENT_TYPE,INSTRUMENT,ISIN,UNDERLYING_SYMBOL,DISPLAY_NAME,SERIES,SECURITY_ID\n'
           b'NSE,E,ES,EQUITY,INE123401234,ABC,ABC Limited,EQ,1\n'
           b'BSE,E,ES,EQUITY,INE123401234,ABC,ABC Limited,A,2\n'
           b'NSE,D,ES,FUTSTK,INE123401234,ABC,ABC Future,XX,3\n'),self.day)
        self.bars=pd.DataFrame({'Open':100.,'Close':101.,'High':104.,'Low':99.,'Volume':90000.},
                               index=pd.bdate_range(end=self.day,periods=255))

    def test_venues(self):
        self.assertEqual(len(self.data),2)
        self.assertNotIn('member',self.data.columns)
        self.assertEqual(choose_list(self.data,['NSE','BSE'],'directory',[],True)[0]['ticker'],'ABC.NS')

    def test_no_supplement(self):
        calls=[]
        def reader(ticker,cutoff):
            calls.append(ticker)
            return self.bars
        r=build(datetime(2026,12,29,18,tzinfo=app.IST),True,'directory',self.data,pause=0,reader=reader)
        self.assertEqual(sorted(calls),['ABC.BO','ABC.NS'])
        self.assertEqual(r['rules'],[])
        self.assertEqual(r['screenable'],2)
        self.assertIn('venues',r['leaders'])
        for row in r['rows']:
            self.assertNotIn('matched_screeners',row)
            self.assertNotIn('Narrow range',row)

    def test_price_checks(self):
        def status(bars):
            return check(self.data.iloc[0].to_dict(),self.day,self.day,20,50000,
                         app.clean_bars,app.indicators,reader=lambda *_:bars)['status']
        self.assertEqual(status(self.bars.iloc[:-10]),'Stale data')
        self.assertEqual(status(self.bars[-50:]),'Short history · need 200')
        self.assertEqual(status(self.bars.assign(Volume=100)),'Below price or volume filter')
        self.assertEqual(status(None),'No price history')
