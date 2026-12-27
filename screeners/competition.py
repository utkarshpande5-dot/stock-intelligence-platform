"""Four long-only research families, pre-selection folds and one subsequent test."""
from datetime import timedelta, date
import numpy as np
import pandas as pd
from screeners.swing import FEATURES, assess, spaced, stats

FOLDS=3
FOLD_DAYS=120
MIN_TRADES=20
FAMILIES={
    'Breakout':'Closes above the prior high on at least normal volume.',
    'Pullback':'Five-day loss of at least 2% while the 50-day EMA remains above the 200-day EMA.',
    'Momentum':'Positive five-day return and at least 5% over 20 days, above EMA 50.',
    'Reversal':'A positive day after a decline in the preceding four sessions, closing in the top 40% of the range.'
}
ADDITIONAL={'flow':'20-day money flow','week_gap':'Weekly close vs EMA 10 (%)',
            'week_slope':'Weekly EMA 10 change (%)','day_gap':'Close vs EMA 20 (%)',
            'day_spread':'EMA 20 vs EMA 50 (%)','one_day':'One-day change (%)'}
FIELDS=[*FEATURES,*ADDITIONAL]
# Fixed order keeps the encrypted journal small and column names stable.
COLUMNS=['Ticker','Signal','Entry date','Exit date','Entry','Stop','Target','Exit','Risk',
         'Net R','Exit type','Prior close','Exit open','Calendar gap','Flags']


def candidates(frame,family):
    if frame.empty:
        return frame
    if family=='Breakout':
        mask=(frame.high_gap>0)&(frame.volume_ratio>=1)
    elif family=='Pullback':
        mask=(frame.momentum<=-2)&(frame.spread>0)
    elif family=='Momentum':
        mask=(frame.momentum>0)&(frame.change20>=5)&(frame.trend>0)
    elif family=='Reversal':
        mask=(frame.one_day>0)&(frame.momentum<frame.one_day)&(frame.strength>=60)
    else:
        raise ValueError('Unknown strategy')
    sub=frame.loc[mask]
    return sub[np.isfinite(sub[FIELDS].to_numpy(dtype=float)).all(axis=1)]


def analysis(frame):
    s=stats(frame)
    values=frame.net.to_numpy(dtype=float)
    gains=values[values>0].sum()
    losses=-values[values<0].sum()
    daily=frame.groupby('exited',sort=True).net.sum()
    curve=np.r_[0.,daily.cumsum().to_numpy(dtype=float)]
    dd=np.maximum.accumulate(curve)-curve
    s.update(profit_factor=round(float(gains/losses),4) if losses else None,
             drawdown=round(float(dd.max()),4) if len(values) else None,
             total=round(float(values.sum()),4),
             breaches=int((values < -1.000001).sum()),
             curve=[[str(d),round(float(r),4)] for d,r in zip(daily.index,curve[1:])])
    return s


def journal(frame):
    out=[]
    for x in frame.itertuples(index=False):
        flags=[]
        if x.gap: flags.append('Gap below stop')
        if x.both: flags.append('Both touched')
        if x.calendar_gap>4: flags.append('Long date gap')
        if x.split: flags.append('Split marker')
        if x.dividend: flags.append('Dividend marker')
        if not x.actions_known: flags.append('Actions unknown')
        out.append([x.ticker,str(x.day),str(x.entered),str(x.exited),
                    *[round(float(v),5) for v in (x.entry,x.stop,x.target,x.exit_price,x.risk,x.net)],
                    ['Unknown','Stop','Target','Time'][int(x.exit_code)],
                    round(float(x.previous),4),round(float(x.open_exit),4),int(x.calendar_gap),
                    ', '.join(flags)])
    return dict(metrics=analysis(frame),trades=out)


def reference_rule(previous):
    """Keep the initial 1.4 snapshot available when the report advances."""
    lab=previous.get('strategies',{})
    if lab.get('replay'):
        return lab['replay']
    ai=lab.get('ai',{})
    if 'competition' in lab or not ai.get('conditions') or not lab.get('test_start'):
        return None
    return dict(rule=ai['conditions'],session=previous['session'],start=lab['test_start'],
                cfg=lab['config'],expected=ai['test'])


def replay(frame,old,cfg):
    if old.get('journal'):
        return old
    if old['cfg']!=cfg:
        return dict(old,notice='Risk or signal settings differ from the previous report.')
    sample=frame[(frame.day>=date.fromisoformat(old['start'])) & (frame.end<=date.fromisoformat(old['session']))]
    for field,op,cut in old['rule']:
        if field not in FEATURES or op not in ('≤','>'):
            return dict(old,notice='This earlier rule cannot be evaluated.')
        # sklearn compares float32 observations against the double precision split.
        x=sample[field].to_numpy(dtype='float32').astype('float64')
        sample=sample.loc[x<=cut if op=='≤' else x>cut]
    picked=spaced(sample,cfg['hold'])
    result=journal(picked)
    same=all(result['metrics'].get(k)==v for k,v in old['expected'].items())
    return dict(old,journal=result,same=same)


def plan(end,cfg):
    """Last development test ends before final evaluation begins."""
    for k in range(FOLDS,0,-1):
        start=end-timedelta(days=k*FOLD_DAYS)
        yield start-timedelta(days=cfg['train_days']),start,start+timedelta(days=FOLD_DAYS)


def window(frame,a,b,c):
    # 'end' always means full 10-bar horizon, even when a stop fired earlier.
    return frame[(frame.day>=a)&(frame.end<b)],frame[(frame.day>=b)&(frame.end<c)]


def rank_families(by_family):
    board=[]
    for name,folds in by_family.items():
        valid=[r for r in folds if r['trades']>=MIN_TRADES and r['dates']>=10 and r['shares']>=5]
        above=sum(1 for r in valid if r['mean']>0)
        grade=float(np.mean([r['mean'] for r in valid])) if valid else None
        qualified=bool(len(valid)==FOLDS and above>=2 and grade>0)
        board.append(dict(name=name,windows=folds,valid=len(valid),positive=above,
                          score=round(grade,5) if grade is not None else None,qualified=qualified))
    return sorted(board,key=lambda r:(not r['qualified'],-r['valid'],
        -r['score'] if r['score'] is not None else float('inf'),r['name']))


def development(frame,boundary,cfg):
    by_family={name:[] for name in FAMILIES}
    for a,b,c in plan(boundary,cfg):
        train,test=window(frame,a,b,c)
        for name,folds in by_family.items():
            chosen=[]
            # Only the training split chooses the leaf. No live signals during development.
            model=assess(candidates(train,name),candidates(test,name),test.iloc[:0],
                         b+(c-b)//2,cfg,['Development'],fields=FIELDS,ledger=chosen)
            picks=chosen[0] if chosen else test.iloc[:0]
            s=analysis(picks)
            s.pop('curve')
            folds.append(dict(s,train=str(a),start=str(b),last=str(c-timedelta(days=1)),
                              conditions=model['conditions'],examples=model['training']['trades']))
    return rank_families(by_family)


def compete(frame,test,today,boundary,day,cfg,reasons,prior):
    # No outcome in the final window is used to select a family.
    board=development(frame[frame.end<boundary],boundary,cfg)
    leader=board[0]
    name=leader['name']
    training=frame[(frame.day>=boundary-timedelta(days=cfg['train_days'])) & (frame.end<boundary)]
    checks=list(reasons)
    if not leader['qualified']:
        checks.append('No family passed development. The leading rule is shown for diagnosis only.')
    rows=[]
    ai=assess(candidates(training,name),candidates(test,name),candidates(today,name),
              boundary+timedelta(days=cfg['test_days']//2),cfg,checks,fields=FIELDS,
              reference=test,ledger=rows)
    ai['family']=name
    ledger={name+' · final test':journal(rows[0] if rows else test.iloc[:0]),
            'Fixed breakout':journal(spaced(test[test.fixed],cfg['hold'])),
            'Common filter':journal(spaced(test,cfg['hold']))}
    result=dict(ai=ai,competition=board,ledgers=ledger)
    if prior:
        result['replay']=replay(frame,prior,cfg)
    return result
