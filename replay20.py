"""Offline, local TejHQ price / event files only. See RESEARCH20.md."""
import argparse
import re
import json
from pathlib import Path
import numpy as np
import pandas as pd
from screeners.events import EVENTS
from screeners.leaders import dense, snapshots, FIELDS
from screeners.portfolio import simulate, compare

def latest(root,venue):
    """Daily exchange files after the common archive, kept separate for a short test."""
    from services.session_repair import read_close
    days=pd.bdate_range('2026-11-02','2026-12-29').union(pd.DatetimeIndex(['2026-11-08']))
    rows=[]
    for d in days:
        if str(d.date()) in ('2026-11-10','2026-11-24','2026-12-25'):
            continue
        p=root/'extra'/(venue+d.strftime('%Y%m%d')+'.txt')
        groups={'EQ','BE','BZ'} if venue=='NSE' else {'A','B','T'}
        quotes=read_close(p.read_bytes(),venue,str(d.date()),allowed_series=groups)
        series=pd.read_csv(p,usecols=['ISIN','SctySrs'],dtype=str,keep_default_na=False)
        for code,group in series[['ISIN','SctySrs']].itertuples(index=False,name=None):
            if code not in quotes or group not in groups:
                continue
            sym,_,prev,bar=quotes[code]
            rows.append([d,sym,code,group,*[bar[k] for k in FIELDS],prev])
    a=pd.DataFrame(rows,columns='date symbol isin series open high low close volume previous'.split())
    a['key']=a['isin'].str[:9]
    return a.drop_duplicates(['date','key'],keep=False)


def read_market(root,venue,start,last,extra=False):
    name=venue.lower()
    frames=[]
    actions=[]
    for y in range(start,last+1):
        filename=f'{name}_{y}.parquet'
        df=pd.read_parquet(root/filename,columns=['date','symbol','isin','series','open','high','low','close','volume'])
        df=df.loc[df['isin'].str.fullmatch('INE[A-Z0-9]{4}01[A-Z0-9]{3}',na=False)
                  & (df.volume>0) & (df.low>0) & df.close.between(df.low,df.high)
                  & df.open.between(df.low,df.high)].copy()
        df['date']=pd.to_datetime(df.date)
        df=df[df.date<='2026-10-30']
        # The first nine characters identify ordinary equity across face value changes.
        df['key']=df['isin'].str[:9]
        df=df.drop_duplicates(['date','key'],keep=False)
        frames.append(df)
        actions.append(pd.read_parquet(root/('events_'+filename)))
    if extra:
        frames.append(latest(root,venue))
        actions.append(actions[-1].iloc[:0])
    days=sorted(set().union(*(set(f.date.unique()) for f in frames)))
    ids=sorted(set().union(*(set(f.key.unique()) for f in frames)))
    m=dense(days,ids)
    tickers=sorted(set().union(*(set(f.symbol.dropna().unique()) for f in frames)))
    m['symbols']=tickers
    m['sym']=np.full(m['reset'].shape,-1,dtype=np.int32)
    basis=np.zeros_like(m['sym'])
    lookup=pd.Index(ids)
    ts=pd.Index(tickers)
    changes={}
    specials={}
    applied=set()
    for frame,events in zip(frames,actions):
        t=m['days'].get_indexer(frame.date)
        k=lookup.get_indexer(frame.key)
        m['prices'][:,t,k]=frame[[i.lower() for i in FIELDS]].to_numpy().T
        m['ordinary'][t,k]=frame.series.isin(['EQ'] if venue=='NSE' else ['A','B'])
        m['sym'][t,k]=ts.get_indexer(frame.symbol)
        basis[t,k]=pd.to_numeric(frame['isin'].str[-3:],errors='coerce').fillna(-1).astype(int)
        if 'previous' in frame:
            close=m['prices'][3,t-1,k]
            changed=(np.abs(frame.previous.to_numpy()/close-1)>.02) | (np.abs(frame.open.to_numpy()/close-1)>.40)
            m['reset'][t[changed],k[changed]]=True
        for e in events.itertuples():
            bonus=re.search(r'bonus[^0-9]{0,12}(\d+)\s*:\s*(\d+)',str(e.raw_subject),re.I)
            if e.type in ('agm','buyback') and not bonus:continue
            i=m['days'].searchsorted(pd.Timestamp(e.ex_date))
            if i>=len(days):continue
            j=lookup.get_indexer([str(e.isin)[:9]])[0]
            symbol=ts.get_indexer([e.symbol])[0]
            if symbol>=0:
                near=np.flatnonzero(m['sym'][i]==symbol)
                if len(near)==1:j=int(near[0])
            if j<0:continue
            if e.type=='dividend':
                prev=m['prices'][3,i-1,j] if i else np.nan
                if (e.cash_amount>0 and e.cash_amount>=.20*prev and e.cash_amount<=1.10*prev
                        and m['prices'][0,i,j]<prev-.5*e.cash_amount):
                    specials[i,j]=float(e.cash_amount)
                elif not bonus:continue
            m['reset'][i,j]=True
            ratio=1.
            if e.type=='split' and e.face_value_to>0:
                ratio=e.face_value_from/e.face_value_to
            split=ratio
            if bonus and int(bonus[2])>0:
                ratio=1+int(bonus[1])/int(bonus[2])
            elif e.type=='bonus' and e.ratio_den>0:
                ratio=1+e.ratio_num/e.ratio_den
            else:ratio=1.
            for kind,factor in [('split',split),('bonus',ratio)]:
                if np.isfinite(factor) and factor>0 and factor!=1 and (i,j,kind) not in applied:
                    changes[i,j]=changes.get((i,j),1.)*factor
                    applied.add((i,j,kind))
    for isin,info in EVENTS.items():
        i=m['days'].searchsorted(pd.Timestamp(info[0]))
        if i<len(days) and isin[:9] in lookup:
            m['reset'][i,lookup.get_loc(isin[:9])]=True
    m['reset'][1:] |= (basis[1:]!=basis[:-1]) & (basis[1:]!=0) & (basis[:-1]!=0)
    m['changes']=changes
    m['specials']=specials
    return m


# Sensitivity only. These three notices were identified in a post-run event audit.
# Exit on the session before the ex-date, with a notice already published.
NOTICES=(
    ('INE455T01','2023-03-06','2023-03-09'),
    ('INE939A01','2024-11-28','2024-12-06'),
    ('INE205A01','2026-04-22','2026-04-30'),
)
PERIODS=[
    ('NSE later test','NSE',2018,2026,'2021-01-01','2026-10-30'),
    ('NSE development','NSE',2011,2020,'2013-01-01','2020-12-31'),
    ('BSE cross-check','BSE',2024,2026,'2025-07-11','2026-10-30'),
    ('NSE recent','NSE',2024,2026,'2026-10-30','2026-12-29'),
    ('BSE recent','BSE',2024,2026,'2026-10-30','2026-12-29'),
]


def benchmark(root,venue,days):
    ticker,name=('NSEI','Nifty 50') if venue=='NSE' else ('BSESN','Sensex')
    prices=pd.read_csv(root/(ticker+'.csv'),index_col='Date')['Close'].sort_index()
    prices=prices.loc[prices.index.isin(days)].dropna()
    first,last=prices.index[0],prices.index[-1]
    if (pd.Timestamp(first)-pd.Timestamp(days[0])).days>3 or last!=days[-1]:
        raise ValueError('Benchmark dates do not match')
    years=(pd.Timestamp(last)-pd.Timestamp(first)).days/365.25
    rel=prices/prices.iloc[0]
    year=rel.groupby(rel.index.str[:4]).last()
    annual=(year/year.shift(fill_value=1)-1)*100
    return dict(name=name,first=first,last=last,observations=len(prices),
                missing=len(days)-len(prices),
                cagr=round(float((rel.iloc[-1]**(1/years)-1)*100),3),
                total=round(float((rel.iloc[-1]-1)*100),3),
                drawdown=round(float((rel/rel.cummax()-1).min()*100),3),
                annual=annual.round(3).to_dict(),
                monthly=(rel.groupby(rel.index.str[:7]).last()*1e6).round(2).to_dict())


def study(root,m,frames,venue,start,end):
    from screeners.portfolio import MODELS, metrics
    book={}
    dates=[]
    def record(label,path,trades):
        if not dates:
            dates.extend(d for d,*_ in path)
        book[label]=pd.DataFrame(trades).to_csv(index=False,float_format='%.6f')
    table=compare(m,frames,start,end,record)
    events=set()
    for code,notice,ex in NOTICES:
        if code not in m['names'] or ex>str(m['days'][-1].date()):
            continue
        i=m['days'].searchsorted(pd.Timestamp(ex))-1
        if i>=0 and m['days'][i]>pd.Timestamp(notice):
            events.add((i,m['names'].index(code)))
    for name,(key,trail) in MODELS.items():
        if end>'2026-10-30':
            run=metrics(*simulate(m,frames,start,end,key,trail,fee=.005))
            table[name]['stress_total']=run.get('total')
            continue
        run=metrics(*simulate(m,frames,start,end,key,trail,flat=events))
        table[name]['notice_cagr']=run.get('cagr')
        table[name]['notice_exits']=run.get('reasons',{}).get('Event close',0)
    return dict(results=table,benchmark=benchmark(root,venue,dates),ledger=book)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    report={}
    for label,venue,first,last,start,end in PERIODS:
        print(label,flush=True)
        m=read_market(args.root,venue,first,last,extra=label.endswith("recent"))
        frames=list(snapshots(m))
        report[label]=study(args.root,m,frames,venue,start,end)
        del m,frames
    args.output.write_text(json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')


if __name__=='__main__':
    main()
