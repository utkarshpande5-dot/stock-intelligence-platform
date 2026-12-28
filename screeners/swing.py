"""Cash-equity swing research. No network access, orders or generated code.

Signals use completed bars. Each simulated trade enters at the next open.
The common eligibility filter and paper plan are independent of the 7 screeners.
"""
from datetime import date, timedelta
import numpy as np
import pandas as pd
from services import context
from screeners.events import split_history

# Edit these for future reports. Each stored report carries its own settings.
CONFIG = dict(lookback=20, volume_multiple=1.5, close_strength=75.0,
              stop_atr=1.5, reward=2.0, max_gap_atr=.5, hold=10,
              cost=.003, train_days=720, test_days=180, depth=3)
FEATURES = {
    'high_gap':'Close vs prior high (%)', 'volume_ratio':'Volume / prior average',
    'strength':'Close in daily range (%)', 'trend':'Close vs EMA 50 (%)',
    'slope':'EMA 50 change over 20 days (%)', 'momentum':'5-day change (%)',
    'atr_pct':'ATR as % of close', 'compression':'5-day / 20-day mean range',
    'spread':'EMA 50 vs EMA 200 (%)', 'change20':'20-day change (%)',
}


def measures(bars, cfg):
    """Every rolling window ends on or before the signal date."""
    c,h,l,v = (bars[x].astype(float) for x in ['Close','High','Low','Volume'])
    n = cfg['lookback']
    ema = c.ewm(span=50,adjust=False).mean()
    slow = c.ewm(span=200,adjust=False).mean()
    prev = c.shift()
    tr = pd.concat([h-l,(h-prev).abs(),(l-prev).abs()],axis=1).max(axis=1)
    atr = tr.rolling(14).mean()
    high = h.shift().rolling(n).max()
    avg_before = v.shift().rolling(n).mean()
    strength = (100*(c-l)/(h-l).replace(0,np.nan)).fillna(0)
    return pd.DataFrame(dict(
        high_gap=100*(c/high-1), volume_ratio=v/avg_before, strength=strength,
        trend=100*(c/ema-1), slope=100*(ema/ema.shift(20)-1),
        momentum=100*(c/c.shift(5)-1), atr_pct=100*atr/c,
        compression=tr.rolling(5).mean()/tr.rolling(20).mean().replace(0,np.nan),
        spread=100*(ema/slow-1), change20=100*(c/c.shift(20)-1),
        atr=atr, previous_high=high, average_volume=v.rolling(20).mean(), slow=slow
    ),index=bars.index)


def fixed_rule(m, cfg):
    return ((m.high_gap>0) & (m.trend>0) & (m.spread>0) & (m.slope>0)
            & (m.volume_ratio>=cfg['volume_multiple']) & (m.strength>=cfg['close_strength']))


def levels(entry, atr, cfg):
    """Prices are unrounded for simulation. Risk includes modelled round-trip costs."""
    distance = cfg['stop_atr']*atr
    costs = entry*cfg['cost']
    risk = distance + costs
    return entry-distance, entry + cfg['reward']*risk + costs, risk


def outcomes(bars, atr, indices, cfg, fills=None):
    """One result per signal. NaN means unfilled, truncated or bad data.

    Use the whole horizon for cutoff decisions, even when the exit was early.
    Stop gaps fill at the worse open. A target gap earns only the target.
    If a bar touches both levels without an opening gap, count the stop first.
    """
    n = cfg['hold']
    result = np.full(len(indices),np.nan)
    reason = np.zeros(len(indices),dtype=np.int8)  # 1 stop, 2 target, 3 timeout
    which = np.flatnonzero(indices+n<len(bars))
    if not len(which) or 'Open' not in bars:
        return result,reason
    i = indices[which]
    o,h,l,c = (bars[k].to_numpy(float) for k in ['Open','High','Low','Close'])
    a = np.asarray(atr,dtype=float)[i]
    entry = o[i+1]
    stop,target,risk = levels(entry,a,cfg)
    alive = np.isfinite(a) & (a>0) & (stop>0) & (abs(entry-c[i])<=cfg['max_gap_atr']*a)
    for j in range(1,n+1):
        k=i+j
        op,hi,lo = o[k],h[k],l[k]
        alive &= np.isfinite(op) & (op>=lo) & (op<=hi) & (op>0)
        down = ((op<=stop) | ((op<target)&(lo<=stop)))
        up = ~down & (hi>=target)
        exit_now = alive & (down | up | (j==n))
        price = np.where(down,np.minimum(op,stop),np.where(up,target,c[k]))
        loc = which[exit_now]
        result[loc] = ((price[exit_now]-entry[exit_now]*(1+cfg['cost']))/risk[exit_now])
        if fills is not None:
            fills['bar'][loc]=k[exit_now]
            fills['exit'][loc]=price[exit_now]
            fills['gap'][loc]=(op<stop)[exit_now]
            fills['both'][loc]=((lo<=stop)&(hi>=target)&(op>stop)&(op<target))[exit_now]
        reason[loc] = np.where(down[exit_now],1,np.where(up[exit_now],2,3))
        alive &= ~exit_now
    return result,reason


def spaced(frame, hold):
    """Keep one observation per security per full horizon, chronologically."""
    if frame.empty:
        return frame
    keep=[]
    next_bar={}
    for i,(key,bar) in enumerate(zip(frame['security'],frame['bar'])):
        if bar>=next_bar.get(key,0):
            keep.append(i)
            next_bar[key]=bar+hold
    return frame.iloc[keep]


def stats(frame):
    n=len(frame)
    return dict(trades=n, dates=int(frame.day.nunique()), shares=int(frame.security.nunique()),
                mean=round(float(frame.net.mean()),5) if n else None,
                win=round(100*float((frame.net>0).mean()),2) if n else None,
                worst=round(float(frame.net.min()),4) if n else None,
                stops=int(frame.exit_code.eq(1).sum()), targets=int(frame.exit_code.eq(2).sum()),
                timed=int(frame.exit_code.eq(3).sum()))


def assess(training, test, current, middle, cfg, blockers, *, fields=None, reference=None, ledger=None):
    """Fit one shallow regression tree. Choose its best leaf on training only."""
    from sklearn.tree import DecisionTreeRegressor
    features=list(fields or FEATURES)
    fit=spaced(training,cfg['hold'])
    base=spaced(test if reference is None else reference,cfg['hold'])
    result=dict(baseline=stats(base), training=stats(fit), checks=list(blockers),
                conditions=[], picks=[], status='Withheld', test=stats(test.iloc[:0]))
    if len(fit)<300 or fit.security.nunique()<5 or fit.day.nunique()<60:
        result['checks'].append('Training needs 300 filled examples across 60 dates and 5 securities.')
        return result
    model=DecisionTreeRegressor(max_depth=cfg['depth'],min_samples_leaf=max(60,int(len(fit)*.05)),
                                random_state=42)
    model.fit(fit[features].to_numpy(dtype=np.float32),fit.net)
    tree=model.tree_
    paths={}
    def visit(i,rules):
        if tree.children_left[i]<0:
            paths[i]=rules
            return
        field=features[tree.feature[i]]
        split=float(tree.threshold[i])
        visit(tree.children_left[i],rules+[[field,'≤',split]])
        visit(tree.children_right[i],rules+[[field,'>',split]])
    visit(0,[])
    leaf=max(paths,key=lambda i:float(tree.value[i,0,0]))
    result['conditions']=paths[leaf]
    if not paths[leaf]:
        result['checks'].append('The tree found no useful split.')
        return result
    def matched(frame):
        if frame.empty:
            return frame
        return frame.loc[model.apply(frame[features].to_numpy(dtype=np.float32))==leaf]
    result['learned']=stats(matched(fit))
    picked=spaced(matched(test),cfg['hold'])
    if ledger is not None:
        ledger.append(picked)
    summary=result['test']=stats(picked)
    halves = result['halves']=[stats(picked[picked.day<middle]),stats(picked[picked.day>=middle])]
    if result['learned']['mean']<=0:
        result['checks'].append('Training results after costs were non-positive.')
    if summary['trades']<40 or summary['dates']<20 or summary['shares']<10:
        result['checks'].append('The later test needs 40 trades across 20 dates and 10 securities.')
    if any(s['trades']<5 or s['mean']<=0 for s in halves):
        result['checks'].append('Each half of the test needs five trades and a positive mean after costs.')
    if not summary['trades'] or summary['mean']<=result['baseline']['mean']:
        result['checks'].append('The test mean must beat the common eligibility filter after costs.')
    if not result['checks']:
        result['status']='Paper research'
        result['picks']=shortlist(matched(current))
    return result


def shortlist(frame):
    if frame.empty:
        return []
    # Independent venue signals. Prefer NSE for an ISIN when both passed.
    frame=frame.sort_values(['isin','exchange'],ascending=[True,False]).drop_duplicates('isin')
    frame=frame.sort_values(['volume_ratio','ticker'],ascending=[False,True])
    out=frame.drop(columns=['isin','fixed'])
    return out.astype(object).where(pd.notna(out),None).to_dict('records')


def partitions(frame, day, cfg):
    boundary=day-timedelta(days=cfg['test_days'])
    first=boundary-timedelta(days=cfg['train_days'])
    train=frame[(frame.day>=first) & (frame.end<boundary)]
    test=frame[(frame.day>=boundary) & (frame.end<=day)]
    return train,test,first,boundary


class StrategyBook:
    """Collect features during the existing provider pass. No additional downloads."""
    def __init__(self, price, volume, cfg=None):
        self.cfg=dict(CONFIG if cfg is None else cfg)
        self.price,self.volume=price,volume
        self.series={}
        self.latest=[]
        self.context=[]
        self.errors=0
        self.processed=0
        self.actions=[]

    def record(self,item,bars):
        if len(bars)<200:
            return
        try:
            parts,event=split_history(item,bars)
            if event:
                self.actions.append(event)
            for index,(offset,part) in enumerate(parts):
                if len(part)>=200:
                    self._collect(item,part,offset,index==len(parts)-1)
            self.processed+=1
        except Exception:
            # Isolate failures from the original daily scan. The UI reports the count.
            self.errors+=1

    def _collect(self,item,bars,offset=0,current=True):
        cfg=self.cfg
        m=measures(bars,cfg).join(context.features(bars))
        summary=context.snapshot(item,bars,m)
        if current and summary is not None:
            self.context.append(summary)
        valid=((np.arange(len(m))>=199)&(bars.Close>=self.price)&(m.average_volume>=self.volume)
               &(bars.Close>m.slow)&(m.atr>0)&(bars.Close>m.atr*(cfg['stop_atr']+cfg['max_gap_atr']))
               & np.isfinite(m[list(FEATURES)]).all(axis=1))
        fixed=fixed_rule(m,cfg)
        last=None
        if current and bool(valid.iloc[-1]):
            last={k:item[k] for k in ['isin','ticker','symbol','exchange','name']}
            last.update(day=bars.index[-1].date().isoformat(),close=float(bars.Close.iloc[-1]),
                        fixed=bool(fixed.iloc[-1]),atr=float(m.atr.iloc[-1]),
                        previous_high=float(m.previous_high.iloc[-1]),
                        **{k:(float(m[k].iloc[-1]) if np.isfinite(m[k].iloc[-1]) else None)
                           for k in [*FEATURES,'week_gap','week_slope','flow','day_gap','day_spread','one_day']})
        sid=item['isin']
        # Only one venue per ISIN contributes historical observations. No pooling.
        if sid not in self.series or item['exchange']=='NSE':
            i=np.flatnonzero(valid.to_numpy())
            fills={k:np.zeros(len(i),dtype=t) for k,t in
                   [('bar','int32'),('exit','float64'),('gap',bool),('both',bool)]}
            net,exit_code=outcomes(bars,m.atr,i,cfg,fills)
            keep=np.isfinite(net)
            j=i[keep]
            if len(j):
                extra=['week_gap','week_slope','flow','day_gap','day_spread','one_day']
                x=m.iloc[j][[*FEATURES,*extra]].astype('float32').reset_index(drop=True)
                k=fills['bar'][keep]
                entry=bars.Open.to_numpy()[j+1]
                stop,target,risk=levels(entry,m.atr.to_numpy()[j],cfg)
                x['ticker']=item['ticker']
                x['entered']=bars.index[j+1].date
                x['exited']=bars.index[k].date
                x['entry']=entry
                x['stop']=stop
                x['target']=target
                x['exit_price']=fills['exit'][keep]
                x['gap']=fills['gap'][keep]
                x['both']=fills['both'][keep]
                x['risk']=risk
                x['previous']=bars.Close.to_numpy()[k-1]
                x['open_exit']=bars.Open.to_numpy()[k]
                x['calendar_gap']=(bars.index[k]-bars.index[k-1]).days
                for col,flag in [('Stock Splits','split'),('Dividends','dividend')]:
                    if col in bars:
                        occurrences=bars[col].fillna(0).ne(0).cumsum().to_numpy()
                        x[flag]=occurrences[k]>occurrences[j]
                    else:
                        x[flag]=False
                x['actions_known']='Stock Splits' in bars and 'Dividends' in bars
                x['security']=sid
                x['bar']=(j+offset).astype('int32')
                x['day']=bars.index[j].date
                x['end']=bars.index[j+cfg['hold']].date
                x['net']=net[keep]
                x['exit_code']=exit_code[keep]
                x['fixed']=fixed.iloc[j].to_numpy()
                if offset and sid in self.series and self.series[sid].ticker.iat[0]==item['ticker']:
                    x=pd.concat([self.series[sid],x],ignore_index=True)
                self.series[sid]=x
        if last is not None:
            self.latest.append(last)

    def finish(self,session,blockers,sector_data=None,prior=None):
        cfg=self.cfg
        day=date.fromisoformat(session)
        today=pd.DataFrame([x for x in self.latest if x['day']==session])
        setup=shortlist(today[today.fixed]) if not today.empty else []
        data=dict(config=cfg,processed=self.processed,errors=self.errors,eligible=len(today),
                  fixed=setup,universe=len(self.series),events=self.actions)
        data['market']=context.market(self.context,session,sector_data,limited=bool(blockers or self.errors))
        if not self.series:
            data['message']='No completed examples with a valid next open are available yet.'
            return data
        frame=pd.concat(self.series.values(),ignore_index=True)
        self.series.clear()
        training,test,first,boundary=partitions(frame,day,cfg)
        data.update(train_start=str(first),test_start=str(boundary),
                    fixed_test=stats(spaced(test[test.fixed],cfg['hold'])))
        reasons=list(blockers)
        if self.errors:
            reasons.append('Some strategy calculations failed.')
        if today.empty:
            reasons.append('No eligible listings in the current session.')
        from screeners.competition import compete
        del training
        data.update(compete(frame,test,today,boundary,day,cfg,reasons,prior))
        return data
