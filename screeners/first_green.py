"""First green after a low-volume decline. Independent paper study, no order APIs."""
from collections import Counter
import numpy as np
import pandas as pd
from services.disclosures import NONE,FOUND,UNKNOWN
from screeners.events import EVENTS
from services.session_repair import SPECIAL
from screeners.swing import levels
from screeners.fund_swing import summary

PLAN=dict(hold=10,stop_atr=1.5,reward=2.,cost=.003)
ARMS={'reversal':'First green','volume':'With falling volume','clear':'Volume + no reported deal',
      'formula':'EMA 8 crosses above 32','combined':'First green + volume + no deal + EMA 8 above 32'}
FAST,SLOW=8,32
WARMUP=3*SLOW

def trend(bars,breaks=()):
    # EMA spans in trading sessions. Restart at every known change of share basis.
    price=bars.Close.to_numpy(dtype=float)
    fast,slow=np.empty(len(price)),np.empty(len(price))
    start=0
    ready=np.zeros(len(price),dtype=bool)
    for stop in sorted({int(k) for k in breaks if 0<k<len(price)})+[len(price)]:
        chunk=pd.Series(price[start:stop])
        fast[start:stop]=chunk.ewm(span=FAST,adjust=False).mean().to_numpy()
        slow[start:stop]=chunk.ewm(span=SLOW,adjust=False).mean().to_numpy()
        ready[start+WARMUP:stop]=True
        start=stop
    above=fast>slow
    crosses=ready & above & ~np.roll(above,1)
    return fast,slow,ready & above,crosses


def patterns(bars):
    """An inclusive first green. It need not exceed yesterday's close or high."""
    o,c,h,l,v=[bars[k].to_numpy(dtype=float) for k in ['Open','Close','High','Low','Volume']]
    prev=np.roll(c,1)
    red=(c<o)&(c<prev)
    vol=(np.roll(v,3)>np.roll(v,2))&(np.roll(v,2)>np.roll(v,1))
    decline=np.roll(red,1)&np.roll(red,2)&np.roll(red,3)
    tr=np.maximum(h-l,np.maximum(abs(h-prev),abs(l-prev)))
    tr[0]=h[0]-l[0]
    atr=pd.Series(tr).rolling(14).mean().to_numpy()
    eligible=(c>=20)&(pd.Series(v).rolling(20).mean().to_numpy()>=50000)&(atr>0)
    green=(c>o)&decline&eligible
    green[:19]=False
    return np.flatnonzero(green),vol,atr

def evaluate(prices,days,i,a,delay=0,ride=None):
    op,close,high,low=prices
    j=i+1+delay
    if j>=len(op):return dict(outcome='Waiting for open',net=None)
    entry=float(op[j])
    stop,target,risk=levels(entry,a,PLAN)
    if not np.isfinite(entry) or not low[j]<=entry<=high[j] or stop<=0:
        return dict(outcome='Invalid opening price',net=None)
    result=dict(entry_day=days[j],entry=round(entry,4),stop=round(stop,4),target=round(target,4),net=None)
    limit=10 if ride is None else 63
    if ride is not None: result['target']=None
    if j+limit>len(op):return dict(result,outcome=f'Waiting for {limit} sessions')
    for k in range(j,j+limit):
        if not np.isfinite(op[k]) or not low[k]<=op[k]<=high[k]:
            return dict(result,outcome='Missing candle')
        if ride is not None and k>j and not ride[k-1]:
            price=op[k];out='Trend exit'
        elif op[k]<=stop or ((ride is not None or op[k]<target) and low[k]<=stop):
            price=min(stop,op[k]);out='Gap stop' if op[k]<stop else 'Stop'
        elif ride is None and high[k]>=target:
            price=target;out='Target'
        elif k==j+limit-1:price=close[k];out='Time'
        else:continue
        net=(price-entry*(1+PLAN['cost']))/risk
        return dict(result,outcome=out,exit_day=days[k],exit=round(float(price),4),
                    net=round(float(net),6),stress=round(float(net-entry*.003/risk),6))

def review(log):
    closed=[r for r in log if r.get('net') is not None]
    out=summary(closed)
    extra=summary([dict(r,net=r['stress']) for r in closed])
    out.update(stress=extra['mean'],wins=sum(x['net']>0 for x in closed),
               targets=sum(x['outcome']=='Target' for x in closed),
               stops=sum('stop' in x['outcome'].lower() for x in closed),
               time=sum(x['outcome']=='Time' for x in closed))
    return out

def results(log):
    valid=[x for x in log if x['covered']]
    tables={key:review([x for x in valid if x[key]]) for key in ARMS}
    tables['all_cross']=review([x for x in log if x['formula']])
    tables['ride']=review([x['ride'] for x in log if x.get('ride')])
    # For an exit-only comparison, replay exactly the longer test's selected entry dates.
    paired=[x for x in log if x.get('ride') and x['ride']['net'] is not None and x['net'] is not None]
    tables['pair10']=review(paired)
    tables['pair63']=review([x['ride'] for x in paired])
    tables['veto']=review([x for x in valid if x['volume'] and x['deal']==FOUND])
    tables['matched']=review([x for x in valid if x['volume'] and x['deal']==NONE])
    tables['later']=summary([dict(x,net=x.get('later')) for x in valid if x['clear'] and x.get('net') is not None])
    return tables

class Study:
    def __init__(self,feed,codes,start):
        self.feed=feed
        self.codes=codes
        self.start=start
        self.records=[]
        self.count=Counter()
        self.bad=Counter()
    def record(self,item,bars,events=()):
        ex=item['exchange']
        if len(bars)<20 or 'Open' not in bars:return
        try:
            log=self.inspect(item,bars,events)
            self.records.extend(log)
            self.count[ex]+=1
        except Exception:
            self.bad[ex]+=1
    def inspect(self,item,bars,events=()):
        isin=item['isin']
        indexes,falling,atr=patterns(bars)
        prices=[bars[k].to_numpy(dtype=float) for k in ['Open','Close','High','Low']]
        op,c,h,l=prices
        v=bars.Volume.to_numpy(dtype=float)
        ds=bars.index.values.astype('datetime64[D]')
        days=ds.astype(str).tolist()
        cuts=set(events)
        if isin in EVENTS:cuts.add(EVENTS[isin][0])
        if 'Stock Splits' in bars:
            cuts.update(days[j] for j in np.flatnonzero(bars['Stock Splits'].fillna(0).to_numpy()))
        breaks=[np.searchsorted(ds,np.datetime64(x,'D')) for x in cuts]
        fast,slow,up,cross=trend(bars,breaks)
        cross &= (c>=20)&(pd.Series(v).rolling(20).mean().to_numpy()>=50000)&(atr>0)
        isgreen=set(indexes)
        feed=self.feed
        calendar=feed.seq if feed else {}
        missing_special = [d for d in SPECIAL if days[0]<d<days[-1] and d not in days]
        def continuous(u,w):
            if any(days[u]<d<=days[w] for d in missing_special):return False
            if not calendar or days[w]>feed.days[-1] or days[u]<feed.days[0]:return True
            return (days[u] in calendar and days[w] in calendar and calendar[days[w]]-calendar[days[u]]==w-u
                    and all(d in calendar for d in days[u:w+1]))
        def altered(u,w):
            return any(days[u]<dt<=days[w] for dt in cuts)
        busy={k:-1 for k in ARMS}
        out=[]
        next_ride=0
        for i in sorted(isgreen | set(np.flatnonzero(cross))):
            d=days[i]
            if d<self.start:continue
            window=days[i-3:i+1]
            if altered(i-19,i):continue
            if not np.isfinite(op[i-3:i+1]).all() or not ((op[i-3:i+1]>=l[i-3:i+1])&(op[i-3:i+1]<=h[i-3:i+1])).all():continue
            status,verified,detail=(feed.check(isin,bars.symbol.iat[i] if 'symbol' in bars else item['symbol'],window,self.codes.get(isin,'')) if feed
                                    else (UNKNOWN,False,'Archive unavailable'))
            consecutive=continuous(i-19,i)
            if not consecutive:
                verified=False
                if status!=FOUND:status=UNKNOWN
                detail=detail or 'Check trading dates'
            # Each variant reserves the same ten sessions on its own timeline.
            dry=bool(i in isgreen and falling[i])
            clear=dry and status==NONE
            flags=dict(reversal=i in isgreen,volume=dry,clear=clear,combined=clear and up[i],
                       formula=cross[i] and consecutive)
            active={k:bool(ok and (verified or k=='formula') and i>=busy[k]) for k,ok in flags.items()}
            for k,ok in active.items():
                if ok:busy[k]=i+10
            a=float(atr[i])
            def fill(delay,ride=False):
                last=min(i+(63 if ride else 10)+delay,len(days)-1)
                if altered(i,last):return dict(outcome='Corporate action',net=None)
                if not continuous(i,last):return dict(outcome='Check session gap',net=None)
                return evaluate(prices,days,i,a,delay,up if ride else None)
            trade=fill(0)
            ride=None
            if flags['formula'] and i>=next_ride:
                next_ride=i+63
                ride=dict(signal=d,isin=isin,**fill(0,True))
            out.append(dict(ticker=item['ticker'],isin=isin,exchange=item['exchange'],signal=d,
                     first=window[0],falling=dry,ride=ride,
                     ema8=round(float(fast[i]),5),ema32=round(float(slow[i]),5),
                     prev8=round(float(fast[i-1]),5),prev32=round(float(slow[i-1]),5),
                     up=bool(up[i]),deal=status,covered=verified,detail=detail,
                     atr=round(a,5),close=round(float(c[i]),4),fall_pct=round(float(100*(c[i-1]/c[i-4]-1)),3),
                     vol_change=round(float(100*(v[i-1]/v[i-3]-1)),3),above_close=bool(c[i]>c[i-1]),
                     later=fill(1).get('net') if active['clear'] else None,
                     candles=[[days[j],round(float(op[j]),3),round(float(c[j]),3),int(v[j])] for j in range(i-3,i+1)]
                             if dry else [],**active,**trade))
        return out
    def finish(self,session,issues=()):
        feed=self.feed
        data={'start':self.start,'last':feed.last if feed else None,
              'checked':max(feed.ok,default=None) if feed else None,
              'built':feed.source if feed else None,'missing':feed.missing if feed else [],
              'issues':list(issues),'exchanges':{}}
        for ex in ['NSE','BSE']:
            log=sorted((x for x in self.records if x['exchange']==ex and x['signal']<=session),
                       key=lambda x:(x['signal'],x['ticker']),reverse=True)
            recs=[x for x in log if x['falling']]
            crosses=[x for x in log if x['formula'] or x.get('ride')]
            def recent(rows):
                count=sum(x['signal']==session for x in rows)
                return rows[:max(1500,count)]
            data['exchanges'][ex]=dict(checked=self.count[ex],errors=self.bad[ex],table=results(log),
                log=recent(recs),total=len(recs),crosses=recent(crosses),total_cross=len(crosses),unverified=sum(not x['covered'] for x in recs))
        return data
