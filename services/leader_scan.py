"""Use the already downloaded bars. Never fetch additional prices or submit orders."""
from collections import Counter, defaultdict
from datetime import date
import json

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from screeners.events import EVENTS
from screeners.leaders import FIELDS, FEATURES, RULE, dense, snapshots, shortlist, MIN_NAMES
from screeners.portfolio import simulate

RANKS={'Momentum 2R':'mom', 'Adaptive 2R':'score'}
VENUES=('NSE','BSE')


def describe(f,m,items,industries):
    by_sector=defaultdict(list)
    for i,j in enumerate(f['col']):
        sector=industries.get(items[j]['isin'])
        if sector:
            by_sector[sector].append(f['rs'][i]*100)
    sectors=[{'Sector':k,'Shares':len(v),'Median excess (pp)':round(float(np.median(v)),2)}
             for k,v in by_sector.items() if len(v)>=5]
    sectors.sort(key=lambda x:-x['Median excess (pp)'])
    picks={}
    for name,key in RANKS.items():
        rows=[]
        for i in shortlist(f,key):
            item=items[f['col'][i]]
            row={k:item[k] for k in ('name','isin','ticker','symbol','exchange')}
            row.update({k:float(f[k][i]) for k in ('close','distance','mom','rs','peer','volume','cmf','high','squeeze','score')})
            row.update(broken=bool(f['broken'][i]),sector=industries.get(item['isin'],'Unclassified'),
                       ranks=[round(float(n)*100,1) for n in f['x'][i]])
            rows.append(row)
        picks[name]=rows
    return dict(size=len(f['col']),breadth=f['breadth'],eligible=int(f['allowed'].sum()),trained=f['trained'],
                through=str(m['days'][f['through']].date()) if f['through'] is not None else None,
                coefficients=dict(zip(FEATURES,f['weights'].tolist())),picks=picks,sectors=sectors)


class LeadersBook:
    def __init__(self):
        self.data={v:{} for v in VENUES}
        self.errors=Counter()
        self.duplicates={v:set() for v in VENUES}

    def observe(self,item,bars):
        venue=item['exchange']
        try:
            if 'Open' not in bars or bars.empty:
                self.errors[venue]+=1
                return
            code=item['isin'][:9]
            if code in self.data[venue]:
                self.duplicates[venue].add(code)
                return
            d=bars.iloc[-670:]
            values=d[list(FIELDS)].to_numpy(dtype=float,copy=True)
            valid=(np.isfinite(values).all(1) & (values>0).all(1)
                   & (values[:,0]>=values[:,2]) & (values[:,0]<=values[:,1])
                   & (values[:,3]>=values[:,2]) & (values[:,3]<=values[:,1]))
            values[~valid]=np.nan
            reset=np.zeros(len(d),dtype=bool)
            if 'Stock Splits' in d:
                reset |= d['Stock Splits'].fillna(0).to_numpy()!=0
            if len(d)>1:
                reset[1:] |= np.abs(values[1:,0]/values[:-1,3]-1)>.40
            self.data[venue][code]=(item,d.index,values,reset)
        except Exception:
            self.errors[venue]+=1

    def _matrix(self,venue,session,calendar,special):
        names=sorted(self.data[venue].keys()-self.duplicates[venue])
        if len(names)<MIN_NAMES:
            return None,None
        seen=Counter()
        for k in names:
            seen.update(self.data[venue][k][1].to_numpy(dtype='datetime64[D]').astype('int64').tolist())
        dates={date.fromordinal(i+date(1970,1,1).toordinal()).isoformat() for i,n in seen.items() if n>=5}
        dates.update(calendar)
        dates.update(special)
        dates=sorted(d for d in dates if d<=session)[-630:]
        if not dates or dates[-1]!=session:
            return None,None
        m=dense(dates,names)
        items=[]
        for j,code in enumerate(names):
            item,index,values,reset=self.data[venue][code]
            items.append(item)
            row=m['days'].get_indexer(index)
            use=row>=0
            m['prices'][:,row[use],j]=values[use].T
            m['reset'][row[use],j]=reset[use]
            info=EVENTS.get(item['isin'])
            if info and info[0] in dates:
                m['reset'][dates.index(info[0]),j]=True
            m['ordinary'][:,j]=item['series'] in (('EQ',) if venue=='NSE' else ('A','B'))
        m.update(changes={},symbols=[item['ticker'] for item in items])
        return m,items

    def finish(self,session,scope,scheduled,blockers,sector_data,prior,calendar=(),special=()):
        mapping,sources=sector_data or ({},[])
        journal=dict(prior or {})
        doc=dict(version=RULE,journal=journal,venues={},sources=sources)
        if scope!='directory':
            doc['error']='Use the full directory for cross-sectional rankings. The saved paper books are preserved.'
            return doc
        for v in VENUES:
            problems=list(blockers)
            status=dict(errors=self.errors[v],duplicates=len(self.duplicates[v]),problems=problems)
            doc['venues'][v]=status
            try:
                m,items=self._matrix(v,session,calendar,special)
                if m is None:
                    problems.append('Too few current histories to rank this exchange.')
                    continue
                with threadpool_limits(limits=1,user_api='blas'):
                    f=next((r for r in snapshots(m,True) if r['t']==len(m['days'])-1),None)
                if f is None:
                    problems.append('Fewer than 50 shares have complete histories and sufficient turnover.')
                    continue
                status.update(describe(f,m,items,mapping))
                if status['errors']>.1*len(items):
                    problems.append('Too many invalid price histories.')
                if problems or not scheduled:
                    continue
                # All-or-nothing update per venue. A rerun cannot rewrite an earlier decision.
                old=journal.get(v,{})
                if old and old.get('version')!=RULE:
                    problems.append('Forward rule version changed. Previous book retained.')
                    continue
                if old.get('date','')>=session:
                    continue
                books={name:simulate(m,[f],session,session,key=key,account=old.get('books',{}).get(name,{}))
                       for name,key in RANKS.items()}
                weeks=old.get('weeks',[])
                if date.fromisoformat(session).weekday()==4:
                    weeks=(weeks+[dict(session=session,breadth=f['breadth'],trained=f['trained'],
                           plans={name:[o['symbol'] for o in b['pending']] for name,b in books.items()})])[-104:]
                saved=dict(version=RULE,date=session,books=books,weeks=weeks)
                journal[v]=json.loads(json.dumps(saved,allow_nan=False))
            except (KeyError,ValueError,IndexError):
                problems.append('Data is incomplete, changed or affected by a corporate action. Forward books are paused for review.')
            except Exception as exc:
                problems.append('Unable to finish this venue. Previous accounts retained. '+type(exc).__name__)
        return doc
