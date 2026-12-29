"""Known ex-dates where a single quoted share no longer captures the holder's assets.
Scope is deliberately narrow. Add verified events by ISIN. Never infer one from a loss.
"""
import pandas as pd

EVENTS={
    'INE205A01025': ('2026-04-30','Vedanta • demerger, four resulting companies',
                     'https://nsearchives.nseindia.com/content/circulars/CMTR73856.pdf'),
    'INE458B01036': ('2026-10-08','Bhagyanagar India → Tieramet, 1 for 1',
                     'https://nsearchives.nseindia.com/corporate/BHAGYANGR_18112026162542_Tieramet_PPT_Q2FY27.pdf')
}

def split_history(item,bars):
    info=EVENTS.get(item['isin'])
    if not info or bars.empty or bars.index[-1]<pd.Timestamp(info[0]):
        return [(0,bars)],None
    n=int(bars.index.searchsorted(pd.Timestamp(info[0])))
    if not n:
        return [(0,bars)],None
    return [(0,bars.iloc[:n]),(n,bars.iloc[n:])],dict(ticker=item['ticker'],date=info[0],name=info[1],url=info[2])
