"""An independent, fixed-rule paper study. Only uses the existing daily price pass."""
from datetime import date,timedelta
import numpy as np
import pandas as pd
from services.fund_data import vintage,previous,DELAY,HOUSE,PANEL
from screeners.events import split_history
from screeners.swing import measures,levels,outcomes,CONFIG

def signals(bars):
    c=bars.Close.astype(float)
    m=measures(bars,CONFIG)
    mid=c.ewm(span=50,adjust=False).mean()
    fast=c.ewm(span=20,adjust=False).mean()
    # Momentum omits the latest 21 sessions. The trigger uses today's completed bar.
    ret6=c.shift(21)/c.shift(126)-1
    ret12=c.shift(21)/c.shift(252)-1
    vol=np.log(c).diff().shift(21).rolling(231).std()*np.sqrt(252)
    score=(ret6+ret12)/2/vol.replace(0,np.nan)
    ready=(np.isfinite(score)&np.isfinite(m.volume_ratio)&m.atr.gt(0)&c.gt(2*m.atr))
    liquid=(c.ge(20)&m.average_volume.ge(50000)&(c*bars.Volume).rolling(20).median().ge(50000000))
    trend=(c>mid)&(mid>m.slow)&(score>0)
    trigger=(c>fast)&(c>bars.High.shift())&(m.volume_ratio>=1.)
    # Skip split/bonus comparisons in the active disclosure window when flagged.
    return pd.DataFrame(dict(score=score,ret6=ret6*100,ret12=ret12*100,atr=m.atr,
        relvol=m.volume_ratio,close=c,ready=ready,liquid=liquid,trend=trend,trigger=trigger),index=c.index)

def summary(log):
    data=[r for r in log if r.get('net') is not None]
    total=len(data)
    if not total:
        return dict(trades=0,mean=None,factor=None,win=None,total=None,worst=None,dates=0,shares=0)
    x=np.array([r['net'] for r in data])
    loss=-x[x<0].sum()
    return dict(trades=total,mean=round(float(x.mean()),4),factor=round(float(x[x>0].sum()/loss),3) if loss else None,
        win=round(float(100*(x>0).mean()),2),total=round(float(x.sum()),4),worst=round(float(x.min()),4),
        dates=len(set(r['signal'] for r in data)),shares=len(set(r['isin'] for r in data)))

def describe(item,m,i,tally):
    f=m.iloc[i]
    blocked=[]
    if not f.ready:
        blocked.append('Need 253 usable bars and valid volatility')
    else:
        if not f.liquid:blocked.append('Liquidity')
        if not f.trend:blocked.append('Trend or momentum')
        if not f.trigger:blocked.append('Price or volume trigger')
    row={k:item[k] for k in ('ticker','isin','name')}
    for k in ['atr','score','close','relvol','ret6','ret12']:
        row[k]=round(float(f[k]),6) if np.isfinite(f[k]) else None
    return dict(row,**tally,why=', '.join(blocked) or 'Signal')

def simulate(bars,m,i,record):
    cfg=CONFIG
    n=cfg['hold']
    row=dict(record,net=None)
    if i+1>=len(bars):
        return dict(row,state='Awaiting open'),None
    entry=float(bars.Open.iloc[i+1]) if 'Open' in bars else np.nan
    atr=float(m.atr.iloc[i])
    if not np.isfinite(entry) or entry<=0 or not bars.Low.iloc[i+1]<=entry<=bars.High.iloc[i+1]:
        return dict(row,state='Missing open'),None
    if (bars.index[i+1]-bars.index[i]).days>7:
        return dict(row,state='Long gap before entry'),None
    if abs(entry-bars.Close.iloc[i])>cfg['max_gap_atr']*atr:
        return dict(row,state='Skipped gap'),None
    stop,target,risk=levels(entry,atr,cfg)
    row.update(entry_date=str(bars.index[i+1].date()),entry=round(entry,4),stop=round(stop,4),target=round(target,4))
    if i+n>=len(bars):
        return dict(row,state='Awaiting full window'),bars.index[-1]+timedelta(days=1)
    until=bars.index[i+n]
    fills={k:np.zeros(1,dtype=t) for k,t in [('bar',int),('exit',float),('gap',bool),('both',bool)]}
    results,codes=outcomes(bars,m.atr,np.array([i]),cfg,fills)
    if not np.isfinite(results[0]):
        return dict(row,state='Check price history'),until
    k=fills['bar'][0]
    return dict(row,state=['Unknown','Stop','Target','Time'][int(codes[0])],
                exit_date=str(bars.index[k].date()),exit=round(float(fills['exit'][0]),4),
                gap_below_stop=bool(fills['gap'][0]),net=round(float(results[0]),6),
                stress=round(float(results[0]-entry*.003/risk),6)),until

class FundBook:
    def __init__(self,feed):
        self.feed=feed
        self.pairs=feed['pairs']
        self.ids=set().union(*self.pairs.values())
        self.venues={}
    def record(self,item,bars):
        if item['isin'] in self.ids and len(bars):
            self.venues.setdefault(item['isin'],{})[item['exchange']]=(item,bars)
    def finish(self,session,blockers=(),delay=DELAY):
        day=date.fromisoformat(session)
        chosen=vintage(day,delay)
        valid={d:v for d,v in self.pairs.items() if d<=chosen}
        current=valid.get(chosen,{})
        universe=set().union(*valid.values())
        studied=set()
        seen=set()
        rows=[]
        log=[]
        issues=list(blockers)
        controls={'first_liquid':[],'price_after_first':[]}
        for code in sorted(universe):
            stocks=self.venues.get(code,{})
            # Use one price series per ISIN. Choose venue by fixed priority, never by outcome.
            if not stocks:
                continue
            item,bars=stocks.get('NSE') or stocks['BSE']
            bars=bars.loc[:session]
            parts,event=split_history(item,bars)
            reserved=None
            busy={k:None for k in controls}
            first_seen=None
            used=set()
            for part,(_,p) in enumerate(parts):
                if p.empty:continue
                m=signals(p)
                # Treat future splits as irrelevant until the ex-date.
                splits=p.index[p['Stock Splits'].fillna(0).ne(0)] if 'Stock Splits' in p else []
                for i,t in enumerate(p.index):
                    if i<252 and t.date()!=day: continue
                    end=vintage(t.date(),delay)
                    if end not in valid:continue
                    tally=valid[end].get(code)
                    check_split=any(previous(end)<s.date()<=end for s in splits)
                    if tally and not check_split and first_seen is None:
                        first_seen=end
                    if not tally and first_seen is None:continue
                    ready=bool(m.ready.iloc[i])
                    liquid=ready and m.liquid.iloc[i] and not check_split
                    passed=bool(liquid and m.trend.iloc[i] and m.trigger.iloc[i])
                    # Controls see exactly the same prices and publication delay. Their positions
                    # have independent clocks. Future fund matches cannot create past membership.
                    if liquid:
                        for key,can_enter in (('first_liquid',tally and end not in used),
                                              ('price_after_first',passed and first_seen is not None)):
                            if not can_enter or (busy[key] is not None and t<busy[key]):
                                continue
                            if key=='first_liquid':used.add(end)
                            info=dict(ticker=item['ticker'],isin=code,month=str(end),signal=str(t.date()))
                            trade,busy[key]=simulate(p,m,i,info)
                            controls[key].append(trade)
                    if not tally:continue
                    if ready:
                        studied.add(code)
                        seen.add((code,end))
                    cooling=reserved is not None and t<reserved
                    if t.date()==day:
                        row=describe(item,m,i,tally)
                        if check_split:row['why']='Share count changed basis'
                        elif passed and cooling:row['why']='Existing test window'
                        rows.append(row)
                    if not passed or cooling: continue
                    tags=dict(ticker=item['ticker'],isin=code,month=str(end),signal=str(t.date()),
                              adds=tally['added'],trims=tally['trimmed'],score=round(float(m.score.iloc[i]),4))
                    trial,reserved=simulate(p,m,i,tags)
                    if part<len(parts)-1 and trial['state'].startswith('Awaiting'):
                        trial['state']='Corporate action review'
                    log.append(trial)
        seen_today={row['isin'] for row in rows}
        if chosen not in valid:issues.append('Required adjacent fund months are missing. Current results are on hold.')
        if set(current)-seen_today:issues.append('Some fund matches have no same-session prices in this scan.')
        if len(valid)<1: issues.append('No comparable monthly portfolios were available by this session.')
        rows.sort(key=lambda r:(r['why']!='Signal',-r['added'],r['trimmed'],
                                -r['score'] if r['score'] is not None else float('inf'),r['ticker']))
        log.sort(key=lambda r:(r['signal'],r['ticker']))
        monthly=[]
        for d,g in valid.items():
            sub=[x for x in log if x['month']==str(d)]
            monthly.append(dict(month=str(d),eligible_from=str(d+timedelta(days=delay)),matches=len(g),
                            priced=sum((s,d) in seen for s in g),signals=len(sub),**summary(sub)))
        stress=summary([dict(x,net=x.get('stress')) for x in log])
        return dict(version=1,stress=stress,delay=delay,source=self.feed['fingerprint'],months=self.feed['months'],
                    rejected=self.feed['rejected'],latest=self.feed['latest'],month=str(chosen),
                    prior=str(previous(chosen)),schemes=len(HOUSE),houses=len(PANEL),expected=len(current),
                    covered=len(studied),universe=len(universe),diagnostics=issues,rows=rows,log=log,
                    metrics=summary(log),monthly=monthly,
                    controls={k:summary(v) for k,v in controls.items()})

def update_forward(history,scope,session,now,research,book):
    """Store first observations per scope and day. Never backfill a live paper signal."""
    saved=[dict(x) for x in (history or [])]
    if not book or research.get('error'):
        return saved
    day=date.fromisoformat(session)
    for entry in saved:
        if entry['scope']!=scope or entry['session']>=session:
            continue
        revised=[]
        for old in entry['signals']:
            if old['state'] not in ('Awaiting open','Awaiting full window','Missing open'):
                revised.append(old)
                continue
            data=book.venues.get(old['isin'],{}).get(old['exchange'])
            if not data or data[0]['ticker']!=old['ticker']:
                revised.append(old)
                continue
            item,bars=data
            p=bars.loc[old['signal']:session].copy()
            if p.empty or p.index[0].date().isoformat()!=old['signal'] or abs(p.Close.iloc[0]-old['close'])>.01:
                revised.append(dict(old,state='Review revised price'))
                continue
            parts,event=split_history(item,p)
            if event and len(parts[0][1])<=CONFIG['hold']:
                revised.append(dict(old,state='Corporate action review'))
                continue
            m=pd.DataFrame({'atr':[old['atr']]*len(p)},index=p.index)
            trade,_=simulate(p,m,0,old)
            revised.append(trade)
        entry['signals']=revised
    if now.date()==day and not research.get('diagnostics') and not any(
            rec['session']==session and rec['scope']==scope for rec in saved):
        pending={s['isin'] for e in saved if e['scope']==scope for s in e['signals']
                 if s['state'] in ('Awaiting open','Awaiting full window','Missing open')}
        signals=[dict(signal=session,isin=x['isin'],ticker=x['ticker'],exchange='NSE' if x['ticker'].endswith('.NS') else 'BSE',
                      adds=x['added'],trims=x['trimmed'],atr=x['atr'],close=x['close'],net=None,state='Awaiting open')
                 for x in research['rows'] if x['why']=='Signal' and x['isin'] not in pending]
        saved.append(dict(session=session,scope=scope,month=research['month'],source=research['source'],signals=signals))
    return saved[-365:]


def forward_review(log):
    """Evidence checks for a human paper review. These cannot publish a live order."""
    closed=[x for x in log if x.get('net') is not None]
    stats=summary(closed)
    dates=sorted({x['signal'] for x in closed})
    months=sorted({x['month'] for x in closed})
    early=set(dates[:len(dates)//2])
    parts=[summary([x for x in closed if (x['signal'] in early)==flag]) for flag in (True,False)]
    months_net=[sum(x['net'] for x in closed if x['month']==m) for m in months]
    ex_top=sum(months_net)-max(months_net,default=0)
    stress=summary([dict(x,net=x.get('stress')) for x in closed])
    checks=[
        ('40 completed paper trades',stats['trades']>=40),
        ('20 signal dates and 10 securities',stats['dates']>=20 and stats['shares']>=10),
        ('6 different disclosure months with completed paper trades',len(months)>=6),
        ('Positive mean in both halves by signal date',all(x['trades']>=5 and x['mean']>0 for x in parts)),
        ('Positive total without the best disclosure month',ex_top>0.000001),
        ('Positive mean at 0.60% cost',stress['trades']==len(closed) and bool(closed) and stress['mean']>0)]
    return dict(checks=checks,passed=all(ok for _,ok in checks),metrics=stats,stress=stress,months=len(months))
