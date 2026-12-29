"""Fixed close-of-day breadth test, independent for each cash venue. No broker calls."""
from collections import defaultdict
from datetime import date, timedelta
import numpy as np
import pandas as pd
from screeners.events import EVENTS
from screeners.multifactor import summarize, EXCHANGES, FactorAudit
from screeners.first_green import Study
from services.session_repair import SPECIAL

LABELS = ('Bullish','Sideways','Bearish','Unknown')
RULE = 'breadth-sma200-40-60-v1'
MIN_NAMES = 50


def label(up, total):
    if total < MIN_NAMES:
        return 'Unknown'
    if 5*up >= 3*total:
        return 'Bullish'
    if 5*up <= 2*total:
        return 'Bearish'
    return 'Sideways'


class Breadth:
    """Count one ISIN per venue. Every value uses bars through that close only."""
    def __init__(self, start, specials=SPECIAL):
        self.start = start
        self.specials = sorted(str(d) for d in specials)
        self.cells = {ex:defaultdict(lambda:[0,0]) for ex in EXCHANGES}
        self.seen = set()
        self.errors = 0

    def add(self, item, bars, events=()):
        venue, isin = item['exchange'],item['isin']
        if len(bars)<200 or (venue,isin) in self.seen:
            return
        days = bars.index
        cuts = set(events)
        if isin in EVENTS:
            cuts.add(EVENTS[isin][0])
        if 'Stock Splits' in bars:
            cuts.update(days[bars['Stock Splits'].fillna(0).ne(0)].strftime('%Y-%m-%d'))
        # Require 200 closes on one basis. Missing special dates never get synthetic bars.
        close = bars.Close
        avg = close.rolling(200).mean()
        use = (avg.notna() & (close>=20) & (bars.Volume.rolling(20).mean()>=50000)
               & (days>=pd.Timestamp(self.start))).to_numpy(copy=True)
        for day in cuts:
            j = days.searchsorted(pd.Timestamp(day))
            use[j:j+199] = False
        for day in self.specials:
            when = pd.Timestamp(day)
            if when not in days:
                j = days.searchsorted(when)
                use[j:j+199] = False
        self.seen.add((venue,isin))
        for day,above in zip(days.values[use].astype('datetime64[D]').astype(str).tolist(),
                             (close>avg).to_numpy()[use].tolist()):
            cell = self.cells[venue][day]
            cell[0] += int(above)
            cell[1] += 1

    def snapshot(self, venue, day):
        up,n = self.cells[venue].get(day,(0,0))
        return dict(names=n, pct=round(100*up/n,2) if n else None, regime=label(up,n))


def division(rows):
    eligible = [x for x in rows if x['regime']!='Unknown']
    keep = [x for x in eligible if x['regime']!='Bearish']
    return dict(before=summarize(eligible), kept=summarize(keep),
                groups={k:summarize([x for x in rows if x['regime']==k]) for k in LABELS})


def study(rows, freq='quarter'):
    result = division(rows)
    periods = defaultdict(list)
    for x in rows:
        day = x['signal']
        key = day[:4] if freq=='year' else day[:4]+' Q'+str(1+(int(day[5:7])-1)//3)
        periods[key].append(x)
    result['periods'] = []
    for key, group in sorted(periods.items()):
        part = division(group)
        a,b = part['before'],part['kept']
        result['periods'].append(dict(period=key, n=a['n'], base=a['mean'], kept=b['n'],
                                      trend=b['mean'], short=b['short'], stress=b['stress']))
    return result


def describe(rows, breadth, venue, session, freq='quarter'):
    complete = [dict(r,regime=breadth.snapshot(venue,r['signal'])['regime'])
                for r in rows if r['passed'] is not None and r['long'] is not None]
    selected = [r for r in complete if r['passed']]
    worst = sorted(selected, key=lambda t:t['long'])[:5]
    return dict(current=breadth.snapshot(venue,session),
                all=study(complete,freq), filtered=study(selected,freq),
                worst=[{k:r.get(k) for k in ('ticker','signal','day','entry','stop','out','exit',
                                              'exit_price','prev_close','open_out','long')} for r in worst],
                flagged=sum(r['state']=='Corporate action' for r in rows),
                gaps=sum(r['state']=='Check session gap' for r in rows))


class FollowUp:
    """Recheck open signals independently of the rolling backtest's reservation dates."""
    def __init__(self, previous, scope, feed):
        self.waiting=defaultdict(list)
        self.feed=feed
        self.outcomes={ex:{} for ex in EXCHANGES}
        for r in previous or []:
            if r['scope']==scope and r['rule']==RULE and 'long' not in r:
                self.waiting[r['venue'],r['isin']].append(r['signal'])

    def observe(self, item, bars):
        ex,isin=item['exchange'],item['isin']
        for day in self.waiting.get((ex,isin),()):
            if not self.feed or day not in self.feed.seq or day>str(bars.index[-1].date()):
                continue
            study=Study(self.feed,{},day)
            log=[x for x in study.inspect(item,bars) if x['signal']==day and x['ride']]
            if log:
                audit=FactorAudit(self.feed)
                audit._add(item,bars,log,())
                self.outcomes[ex][day,isin]=audit.data[ex][0]


def forward(previous, scope, session, scheduled, snapshots, factors, usable, follow=None):
    """Freeze only same-day scheduled signals. No backfill from retrospective results."""
    floor = str(date.fromisoformat(session)-timedelta(days=410))
    records = [dict(x) for x in previous or [] if x['signal']>=floor and x['rule']==RULE]
    for venue in EXCHANGES:
        current = {(x['signal'],x['isin']): x for x in factors.data[venue]}
        known = set()
        reserved = set()
        seq = factors.feed.seq if factors.feed else {}
        for row in records:
            if row['venue']!=venue or row['scope']!=scope:
                continue
            key = row['signal'],row['isin']
            known.add(key)
            if session in seq and row['signal'] in seq and seq[session]-seq[row['signal']] < 63:
                reserved.add(row['isin'])
            if 'long' in row or not usable:
                continue
            candidate = (follow.outcomes[venue] if follow else current).get(key)
            if not candidate or not candidate['passed'] or candidate['ticker']!=row['ticker']:
                row['status']='Unmatched on replay'
            elif any(row[k]!=candidate[k] for k in ('close','momentum','sma200','volume','atr')):
                row['status']='Inputs revised'
            elif candidate['long'] is not None:
                row.update({k:candidate[k] for k in ('long','short','stress')},status='Completed')
            else:
                row['status']=candidate['state']
        if not scheduled or not usable:
            continue
        regime = snapshots.snapshot(venue,session)['regime']
        if regime=='Unknown':
            continue
        for key,x in current.items():
            if x['signal']!=session or not x['passed'] or key in known or x['isin'] in reserved:
                continue
            record = {k:x[k] for k in ('ticker','signal','isin','close','momentum','sma200','volume','atr')}
            records.append(dict(record,rule=RULE,scope=scope,venue=venue,regime=regime,status='Waiting for open'))
    return records
