"""End-of-day interpretation of seven user-selected filters. No trade commands.
Unknown inputs never count as matches. All series run oldest to newest.
"""
import numpy as np
import pandas as pd

# Labels, original public slugs and implementation notes.
RULES = [
    ("Tight close", "3-week-tight-close-19",
     "Three weekly closes within 3.01%, price above ₹30 and at least 30% over the low three calendar months ago. Requires market cap over ₹1 crore and 50-day mean volume ≥10,000."),
    ("5D breakout", "5d-range-bo",
     "Four lower highs relative to day −5. The daily and final 15-minute closes must both beat that high. Also checks price and 50-day liquidity."),
    ("Narrow range", "4-days-range-contraction",
     "True range below all six prior ranges. Uses cash shares in the NSE stock futures group. Eligibility comes from the directory. No derivatives are scanned or traded."),
    ("ATR + bands", "volatility-contraction-with-atr-and-bb-gap-atstocksbyprakhar",
     "Rising EMA structure, proximity to 52-week high, tight 3, 5 and 23-day ranges, volume, cap, ATR and band width. Assumes (upper − lower) / lower ≤20%."),
    ("BOSS", "boss-scanner-for-btst",
     "Checks rising volume, daily, weekly and monthly RSI and bands, plus a monthly 30/50 weighted moving average crossover. Needs 51 monthly observations."),
    ("Near high", "stock-near-5-of-52-week-high",
     "Within 5% of a 252-session high, with trend, price and cap filters, non-decreasing FII ownership over three quarters and rising diluted EPS over four years."),
    ("Momentum", "momentum-stocks-797",
     "Price above ₹30, 50-day average volume ≥50,000, and a gain of ≥20% over the low exactly five sessions ago or ≥30% above the low 30 or 90 sessions ago."),
]
NAMES = [r[0] for r in RULES]
FACTS = ["market_cap_cr", "close_15m", "fii_q0", "fii_q1", "fii_q2",
         "eps_y0", "eps_y1", "eps_y2", "eps_y3"]
YES, NO = "Match", "No"


def wild(series, n):
    # Seed the recursion using the simple mean.
    values = series.dropna().to_numpy(dtype=float)
    if len(values) < n:
        return np.array([])
    arr = np.empty(len(values) - n + 1)
    arr[0] = values[:n].mean()
    for j, value in enumerate(values[n:], start=1):
        arr[j] = (arr[j - 1] * (n - 1) + value) / n
    return arr


def rsi(s):
    change = s.diff()
    up = wild(change.clip(lower=0), 14)[-1]
    down = wild((-change).clip(lower=0), 14)[-1]
    return 100 * up / (up + down) if up + down else 50


def wma(s, n):
    return float(np.average(s.tail(n), weights=np.arange(1, n+1)))


def band(s):
    window = s.tail(20)
    width = 2 * window.std(ddof=0)
    return window.mean() - width, window.mean() + width


def yn(value):
    return YES if value else NO


def rules(bars, member, facts=None):
    """Each result is Match, No or a named missing requirement."""
    facts = facts or {}
    if len(bars) < 200:
        return {key: "Need 200 days" for key in NAMES}
    c, h, l, v = bars.Close, bars.High, bars.Low, bars.Volume
    price = c.iloc[-1]
    mean50 = v.tail(50).mean()
    prev = c.shift(1)
    tr = pd.concat([h-l, (h-prev).abs(), (l-prev).abs()], axis=1).max(axis=1)
    wkey, mkey = c.index.to_period("W-FRI"), c.index.to_period("M")
    weekly = c.groupby(wkey).last()
    monthly = c.groupby(mkey).last()
    month_lows = l.groupby(mkey).min()
    base = month_lows.get(mkey[-1]-3, np.nan)
    cap = facts.get("market_cap_cr")
    tight = price > 30 and mean50 >= 10000 and weekly.tail(3).max()/weekly.tail(3).min() <= 1.0301
    if not tight:
        one = NO
    elif not np.isfinite(base):
        one = "Need prior month"
    elif price < base * 1.3:
        one = NO
    else:
        one = "Need cap" if cap is None else yn(cap > 1)
    anchor = h.iloc[-6]
    breakout = price > 30 and price*mean50 > 50_000_000 and h.iloc[-5:-1].max() < anchor and price > anchor
    two = NO if not breakout else ("Need 15m" if "close_15m" not in facts else yn(facts["close_15m"] > anchor))
    if member is None:
        three = "Need group"
    else:
        three = yn(member and tr.iloc[-1] < tr.iloc[-7:-1].min())
    ema = {n: c.ewm(span=n, adjust=False).mean().iloc[-1] for n in (20,21,50,150,200)}
    lo, hi = band(c)
    atr = wild(tr, 10)
    widths = all(h.tail(n).max()/l.tail(n).min() <= maximum
                 for n,maximum in ((23,1.30),(5,1.20),(3,1.14)))
    condition = (price > ema[50] > ema[150] > ema[200] and v.iloc[-1] > 5000
                 and widths and lo > 0 and (hi-lo)/lo <= .20 and atr[-1] <= min(atr[-20:]))
    highs = h.groupby(wkey).max()
    if not condition or (cap is not None and not 100 < cap <= 40000):
        four = NO
    elif len(highs) < 52:
        four = "Need 52 weeks"
    elif price <= .75*highs.tail(52).max():
        four = NO
    else:
        four = "Need cap" if cap is None else YES
    if len(monthly) < 51:
        five = "Need 51 months"
    else:
        five = yn(v.iloc[-1] > v.tail(20).mean()
                  and all(s.iloc[-1] > band(s)[1] and rsi(s) > 60 for s in (c, weekly, monthly))
                  and wma(monthly,30) > wma(monthly,50) > 60
                  and wma(monthly.iloc[:-1],30) <= wma(monthly.iloc[:-1],50))
    if len(c) < 252:
        six = "Need 252 days"
    elif not (price >= .95*h.tail(252).max() and price > c.iloc[-66] and price > 10
              and ema[20] > ema[50] and price > ema[21]):
        six = NO
    elif cap is not None and cap >= 50000:
        six = NO
    else:
        a = [facts.get(f"fii_q{i}") for i in range(3)]
        b = [facts.get(f"eps_y{i}") for i in range(4)]
        if None not in a and not a[0] >= a[1] >= a[2]:
            six = NO
        elif None not in b and not b[0] > b[1] > b[2] > b[3]:
            six = NO
        else:
            missing = [label for label,flag in (("cap",cap is None),("FII",None in a),("EPS",None in b)) if flag]
            six = "Need " + "/".join(missing) if missing else YES
    seven = yn(price > 30 and mean50 >= 50000 and any(
        price >= l.iloc[-1-offset] * factor for offset,factor in [(5,1.20),(30,1.30),(90,1.30)]))
    return dict(zip(NAMES, [one,two,three,four,five,six,seven]))
