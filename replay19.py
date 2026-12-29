"""Optional independent, offline reproduction. Input layout is documented in RESEARCH19.md."""
from collections import defaultdict
from pathlib import Path
import sys
import json
import pandas as pd
from screeners.regime import Breadth, describe
from screeners.first_green import Study
from screeners.multifactor import FactorAudit
from services.disclosures import Deals
from services.session_repair import read_close

EARLY='--early' in sys.argv
END='2020-10-30' if EARLY else '2026-12-28'
STARTS=('2015-07-31',) if EARLY else ('2021-09-24','2025-12-28')
FIELDS='date symbol isin open high low close volume series'.split()


def load(root,venue):
    name=venue.lower()
    frames=[]
    actions=defaultdict(set)
    last=min(END,'2026-10-30')
    years=range(2014,2021) if EARLY else range(2020 if venue=='NSE' else 2024,2027)
    for year in years:
        filename=f'{name}_{year}.parquet'
        frame=pd.read_parquet(root/filename,columns=FIELDS)
        frames.append(frame[frame.date.astype(str)<=last])
        events=pd.read_parquet(root/('events_'+filename))
        for r in events[~events.type.isin(['dividend','buyback','agm'])].itertuples():
            if str(r.ex_date)<=last:
                actions[r.isin].add(str(r.ex_date))
                actions[r.symbol].add(str(r.ex_date))
    daily=[]
    for stamp in ([] if EARLY else pd.bdate_range('2026-11-02',END).union(pd.DatetimeIndex(['2026-11-08']))):
        day=str(stamp.date())
        if day in ('2026-11-10','2026-11-24','2026-12-25'):
            continue
        path=root/'extra'/f"{venue}{day.replace('-','')}.txt"
        # Uncompressed exchange CSV. Preserve security identity, reject duplicate lines.
        raw=path.read_bytes()
        valid=read_close(raw,venue,day)
        df=pd.read_csv(path,usecols=['SctySrs','ISIN'],dtype=str)
        series=set(['EQ','BE','BZ'] if venue=='NSE' else ['A','B','T'])
        for s,i in df[['SctySrs','ISIN']].itertuples(index=False,name=None):
            if s not in series or i not in valid:
                continue
            symbol,_,_,p=valid[i]
            daily.append((stamp.date(),symbol,i,p['Open'],p['High'],p['Low'],p['Close'],p['Volume'],s))
    if daily:
        frames.append(pd.DataFrame(daily,columns=FIELDS))
    panel=pd.concat(frames,ignore_index=True)
    panel=panel.loc[panel['isin'].str.fullmatch('INE[A-Z0-9]{4}01[A-Z0-9]{3}',na=False)&
                    panel.volume.gt(0)&panel.low.gt(0)&panel.close.between(panel.low,panel.high)].copy()
    panel['date']=pd.to_datetime(panel.date)
    panel=panel.drop_duplicates(['date','isin'],keep=False).sort_values(['isin','date']).set_index('date')
    return panel.rename(columns={s:s.title() for s in ['open','high','low','close','volume']}),actions


def replay(root,venue,simulate_gaps=False):
    panel,actions=load(root,venue)
    names=panel.groupby(level=0).size()
    days=names.index.strftime('%Y-%m-%d').tolist()
    print(venue,len(panel),len(days),days[0],days[-1],'last signal',days[-64],flush=True)
    assert END==days[-1] and (EARLY or {'2026-02-01','2026-11-08'}<=set(days))
    feed=Deals(set(days),set(),days[0],END,'Price archive')
    if simulate_gaps:
        # Retain the correct session calendar but mask the two price rows.
        # Leave the original 1.8 feature lookback intact for this diagnostic.
        panel=panel[~panel.index.isin(pd.to_datetime(['2026-02-01','2026-11-08']))]
    starts=STARTS[-1:] if simulate_gaps else STARTS
    breadth=Breadth(starts[0], [x for x in days if pd.Timestamp(x).weekday()>=5])
    studies={k:Study(feed,{},k) for k in starts}
    checks={k:(FactorAudit(feed, specials=()) if simulate_gaps else FactorAudit(feed)) for k in starts}
    for isin,bars in panel.groupby('isin',sort=False):
        if len(bars)<200 or str(bars.index[-1].date())<starts[0]:
            continue
        action=set.union(actions[isin],*(actions[n] for n in bars.symbol.unique()))
        item=dict(isin=isin,symbol=bars.symbol.iat[-1],exchange=venue,ticker='unassigned')
        breadth.add(item,bars,action)
        for key in starts:
            if str(bars.index[-1].date())<key:
                continue
            log=studies[key].inspect(item,bars,action)
            for row in log:
                row['ticker']=bars.at[pd.Timestamp(row['signal']),'symbol']+('.NS' if venue=='NSE' else '.BO')
            checks[key]._add(item,bars,log,action)
    out={}
    for key,mode in zip(starts,['Gap test'] if simulate_gaps else ['History','One year']):
        rows=checks[key].data[venue]
        z=describe(rows,breadth,venue,END,'year' if mode=='History' else 'quarter')
        # One observation per ISIN at most every 63 sessions, only complete pairs.
        z.update(start=key, end=days[-64], session=END, listings=len(breadth.seen))
        print(venue,mode,flush=True)
        for label in ['all','filtered']:
            for kind in ['before','kept']:
                a=z[label][kind]
                print(label,kind,a['first'],a['last'],a['n'],a['mean'],a['stress'],a['factor'],flush=True)
        if simulate_gaps:
            # No synthetic market labels. Count every pair with calculable 1.8 factors.
            from screeners.multifactor import summarize
            chosen=[x for x in rows if x['passed'] and x['long'] is not None]
            out[mode]=dict(summary=summarize(chosen), gaps=z['gaps'])
            print('Gap test, all conditions',out[mode],flush=True)
        else:
            out['Earlier' if EARLY else mode]=z
    return out

def assemble(root):
    """Include the archived dividend flags on unusually large price-only losses."""
    results={}
    for venue in ('NSE','BSE'):
        data=json.loads((root/(venue+'_summary.json')).read_text())
        data.update(json.loads((root/(venue+'_gaps.json')).read_text()))
        if venue=='NSE':
            data.update(json.loads((root/'early/NSE_summary.json').read_text()))
        for mode in ('Earlier','History','One year'):
            for trade in data.get(mode,{}).get('worst',[]):
                day=trade['out']
                base=root/'early' if mode=='Earlier' else root
                events=pd.read_parquet(base/f"events_{venue.lower()}_{day[:4]}.parquet")
                symbol=trade['ticker'].rsplit('.',1)[0]
                hit=events[(events.type=='dividend') & (events.symbol==symbol)
                           & (events.ex_date.astype(str)==day)]
                if len(hit)==1 and pd.notna(hit.cash_amount.iloc[0]):
                    trade['dividend']=float(hit.cash_amount.iloc[0])
        results[venue]=data
    return results

if __name__=='__main__':
    base=Path(sys.argv[1])
    if '--assemble' in sys.argv:
        print(json.dumps(assemble(base),indent=2,allow_nan=False))
        sys.exit()
    test_gaps='--gaps' in sys.argv
    if test_gaps:
        if EARLY:
            raise SystemExit('Choose either --early or --gaps')
    venues=[v for v in sys.argv[2:] if v in ('NSE','BSE')]
    for v in (['NSE'] if EARLY else (venues or ['NSE','BSE'])):
        data=replay(base,v,test_gaps)
        (base/(v+('_gaps.json' if test_gaps else '_summary.json'))).write_text(json.dumps(data,allow_nan=False))
