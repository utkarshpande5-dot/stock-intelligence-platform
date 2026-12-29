"""A fixed screen over the existing 63-session crossover schedule. Paper research only."""
from bisect import bisect_right
from collections import Counter
import math
import numpy as np
from screeners.events import EVENTS
from services.session_repair import SPECIAL

MIN_MOMENTUM = 0.5
MIN_RELATIVE_VOLUME = 1.0
MAX_DETAIL = 1000
EXCHANGES = ("NSE", "BSE")


def features(close, volume, i, last_break=-1):
    """Only the signal close and the 252 previous observations may affect a decision."""
    if i < 252 or i - 252 < last_break:
        return None
    c = close[i-252:i+1]
    v = volume[i-20:i+1]
    if not (np.isfinite(c).all() and np.isfinite(v).all() and c.min() > 0 and v.min() > 0):
        return None
    sigma = float(np.std(np.diff(np.log(c)), ddof=1) * np.sqrt(252))
    if sigma < 1e-10:
        return None
    score = float(((c[-1]/c[-127]-1) + (c[-1]/c[0]-1)) / (2*sigma))
    ratio = float(v[-1]/v[:-1].mean())
    ma = float(c[-200:].mean())
    passed = bool(score >= MIN_MOMENTUM and c[-1] > ma and ratio >= MIN_RELATIVE_VOLUME)
    return dict(momentum=round(score, 5), volume=round(ratio, 5), sma200=round(ma, 4), passed=passed)


def summarize(rows):
    n = len(rows)
    if not n:
        return dict(n=0, dates=0, stocks=0, mean=None, short=None, delta=None, median=None,
                    stress=None, trimmed=None, win=None, worst=None, factor=None, first=None, last=None)
    x = np.array([r["long"] for r in rows])
    y = np.array([r["short"] for r in rows])
    loss = -x[x < 0].sum()
    dates = {r["signal"] for r in rows}
    drop = math.ceil(n/100)
    def rnd(v):
        return round(float(v), 5)
    return dict(n=n, dates=len(dates), stocks=len({r["isin"] for r in rows}),
                mean=rnd(x.mean()), short=rnd(y.mean()), delta=rnd((x-y).mean()),
                median=rnd(np.median(x)), win=rnd(100*(x>0).mean()), worst=rnd(x.min()),
                factor=rnd(x[x>0].sum()/loss) if loss else None,
                stress=rnd(np.mean([r['stress'] for r in rows])),
                trimmed=rnd(np.sort(x)[:-drop].mean()) if n >= 100 else None,
                first=min(dates), last=max(dates))


def missing_dates(feed, dates, i, span):
    if not feed or not feed.days:
        return []
    end = min(i+span, len(dates)-1)
    if dates[i] < feed.days[0] or dates[end] > feed.days[-1]:
        return []
    a = bisect_right(feed.days, dates[i])
    b = bisect_right(feed.days, dates[end])
    return sorted(set(feed.days[a:b]).difference(dates[i+1:end+1]))


class FactorAudit:
    """Collect only existing signals. This module never selects earlier fills using future bars."""
    def __init__(self, feed, specials=SPECIAL):
        self.specials = specials
        self.feed = feed
        self.data = {ex: [] for ex in EXCHANGES}
        self.errors = Counter()
        self.missing = {ex: Counter() for ex in EXCHANGES}

    def record(self, item, bars, log, events=()):
        ex = item["exchange"]
        if not any(r.get("ride") or r.get("formula") for r in log):
            return
        try:
            self._add(item, bars, log, events)
        except Exception:
            self.errors[ex] += 1

    def _add(self, item, bars, log, events):
        ex = item["exchange"]
        close = bars.Close.to_numpy(dtype=float)
        volume = bars.Volume.to_numpy(dtype=float)
        dates = bars.index.values.astype('datetime64[D]').astype(str).tolist()
        pos = {day: j for j,day in enumerate(dates)}
        cuts = set(events)
        if item["isin"] in EVENTS:
            cuts.add(EVENTS[item["isin"]][0])
        if "Stock Splits" in bars:
            cuts.update(dates[j] for j in np.flatnonzero(bars["Stock Splits"].fillna(0).to_numpy()))
        reset = sorted(np.searchsorted(dates, list(cuts)).tolist()) if cuts else []
        absent = [d for d in self.specials if dates[0]<d<dates[-1] and d not in pos]
        batch, gaps = [], Counter()
        for row in log:
            ride = row.get("ride")
            if not ride and not row["formula"]:
                continue
            t = row["signal"]
            i = pos[t]
            for window, outcome in [(10, row["outcome"] if row["formula"] else None),
                                    (63, ride["outcome"] if ride else None)]:
                if outcome == "Check session gap":
                    missing = missing_dates(self.feed, dates, i, window)
                    for day in missing or ["Other mismatch"]:
                        gaps[(window,day)] += 1
            if not ride:
                continue
            last = max((j for j in reset if j <= i), default=-1)
            f = features(close, volume, i, last)
            if f and any(dates[i-252]<day<=t for day in absent):
                f = None
            pair = ride["net"] is not None and row["net"] is not None
            if pair and (row["entry_day"] != ride["entry_day"] or row["entry"] != ride["entry"]):
                raise ValueError("Mismatched fills")
            state = "Completed" if pair else ride["outcome"] if ride["net"] is None else row["outcome"]
            k = pos.get(ride.get("exit_day"))
            trace = {} if k is None else dict(exit_price=ride.get('exit'), prev_close=float(close[k-1]),
                                               open_out=float(bars.Open.iat[k]))
            batch.append(dict(atr=row.get('atr'), **trace, signal=t, ticker=row["ticker"], isin=row["isin"], close=row["close"],
                              entry=ride.get("entry"), day=ride.get("entry_day"), stop=ride.get("stop"),
                              out=ride.get("exit_day"), exit=ride.get("outcome"), state=state,
                              short=row["net"] if pair else None, long=ride["net"] if pair else None,
                              stress=ride.get("stress") if pair else None, **(f or {"passed":None})))
        self.data[ex].extend(batch)
        self.missing[ex].update(gaps)

    def finish(self, session, comparison):
        result = {}
        for ex in EXCHANGES:
            rows = sorted(self.data[ex], key=lambda r:(r["signal"],r["ticker"]), reverse=True)
            matched = [r for r in rows if r["long"] is not None]
            available = [r for r in matched if r["passed"] is not None]
            selected = [r for r in available if r["passed"]]
            base = comparison["exchanges"][ex]
            a,b = base["table"]["pair10"], base["table"]["pair63"]
            if (base["errors"] or self.errors[ex] or len(matched)!=a["trades"] or len(matched)!=b["trades"]
                or any(r["signal"]>session for r in rows)):
                result[ex] = dict(error="Some histories or matched entries failed validation. Results withheld.")
                continue
            summary = summarize(matched)
            if matched and (abs(summary["mean"]-b["mean"])>.00006 or abs(summary["short"]-a["mean"])>.00006):
                result[ex] = dict(error="Paired averages did not reconcile. Results withheld.")
                continue
            def period(r):
                return r["signal"][:4]+" Q"+str(1+(int(r["signal"][5:7])-1)//3)
            quarters = []
            for q in sorted({period(r) for r in matched}):
                control = summarize([r for r in available if period(r)==q])
                screen = summarize([r for r in selected if period(r)==q])
                quarters.append(dict(quarter=q,eligible=control["n"],control=control["mean"],
                                     kept=screen["n"],short=screen["short"],trend=screen["mean"]))
            recent = max(MAX_DETAIL, sum(r["signal"]==session for r in rows))
            result[ex] = dict(all=summary, available=summarize(available), selected=summarize(selected),
                              excluded=summarize([r for r in available if not r["passed"]]),
                              states=dict(Counter(r["state"] for r in rows)), total=len(rows),
                              gaps=[dict(window=w,day=d,count=k) for (w,d),k in self.missing[ex].most_common(60)],
                              quarters=quarters, detail=rows[:recent])
        return dict(exchanges=result, calendar=bool(self.feed and self.feed.days),
                    start=comparison["start"], issues=comparison["issues"])
