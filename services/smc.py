"""Confirmed structure for daily cash and five-minute stock option research.

Indicator logic adapted from Smart Money Concepts (SMC), © LuxAlgo.
https://www.luxalgo.com/library/indicator/smart-money-concepts-smc/
CC BY-NC-SA 4.0 https://creativecommons.org/licenses/by-nc-sa/4.0/
Changes: Python calculation of internal breaks and strong swing extremes,
default 5/50 lengths and confluence filter off. No drawings or other modules.
This adaptation is distributed under the same CC BY-NC-SA 4.0 license.
"""

import numpy as np

INTERNAL = 5
SWING = 50
WINDOW = 252


def _pivots(high, low, bars):
    """Emit the pivot index on its confirmation day, never on the pivot day."""
    # Each column is an independent instrument. Compare to the following
    # 'bars' prices only once these candles have closed.
    up = np.zeros(high.shape, dtype=bool)
    down = np.zeros_like(up)
    highs = np.lib.stride_tricks.sliding_window_view(high[1:], bars, axis=0)
    lows = np.lib.stride_tricks.sliding_window_view(low[1:], bars, axis=0)
    up[bars:] = high[:-bars] > highs.max(axis=-1)
    down[bars:] = low[:-bars] < lows.min(axis=-1)
    was_low = np.zeros(high.shape[1], dtype=bool)
    for t in range(len(high)):
        # The high has priority for an outside bar. Only a leg change
        # confirms a pivot. The initial leg awaits a low.
        is_low = ~up[t] & (was_low | down[t])
        yield t - bars, was_low & ~is_low, ~was_low & is_low
        was_low = is_low


def signals(high, low, close, *, bearish=False):
    """Return {column: (pivot index, prior opposite break index, level)} at last close."""
    high, low, close = (np.asarray(a, dtype=float) for a in (high, low, close))
    if (
        high.ndim != 2
        or high.shape != low.shape
        or high.shape != close.shape
        or len(high) != WINDOW
    ):
        raise ValueError("Expected aligned 252-session windows")
    valid = (np.isfinite(high) & (high >= close) & (close >= low) & (low > 0)).all(
        axis=0
    )
    n = high.shape[1]
    swing_high, swing_low, inner_high, inner_low = np.full((4, n), np.nan)
    pivot, prior_break = np.full((2, n), -1, dtype=int)
    high_used, low_used = np.zeros((2, n), dtype=bool)
    inner = _pivots(high, low, INTERNAL)
    swing = _pivots(high, low, SWING)
    for t, ((i, ih, il), (j, sh, sl)) in enumerate(zip(inner, swing)):
        if t < INTERNAL:
            continue
        if t >= SWING:
            swing_high[sh] = high[j, sh]
            swing_low[sl] = low[j, sl]
        was_below = close[t - 1] <= inner_high
        was_above = close[t - 1] >= inner_low
        inner_high[ih] = high[i, ih]
        pivot[il if bearish else ih] = i
        high_used[ih] = False
        inner_low[il] = low[i, il]
        low_used[il] = False

        # A matching swing level belongs to the swing layer. Undefined
        # comparisons, including != in Pine v6, never qualify.
        bull = (
            was_below
            & (close[t] > inner_high)
            & ~high_used
            & np.isfinite(swing_high)
            & (inner_high != swing_high)
        )
        bear = (
            was_above
            & (close[t] < inner_low)
            & ~low_used
            & np.isfinite(swing_low)
            & (inner_low != swing_low)
        )
        if t == WINDOW - 1:
            # Continuation (BOS) and unknown bias are excluded.
            current = bear if bearish else bull
            levels = inner_low if bearish else inner_high
            return {
                int(k): (int(pivot[k]), int(prior_break[k]), float(levels[k]))
                for k in np.flatnonzero(valid & current & (prior_break >= 0))
            }
        high_used |= bull
        low_used |= bear
        prior_break[bull] = t if bearish else -1
        prior_break[bear] = -1 if bearish else t


def evaluate(days, high, low, close, units):
    """Normalise splits and bonuses into last-session units for each column."""
    if (
        len(days) != WINDOW
        or units.shape != close.shape
        or not np.all(np.isfinite(units) & (units > 0))
    ):
        raise ValueError("Incomplete price adjustment window")
    ratio = units / units[-1]
    prices = [
        np.round(np.round(x.astype(float), 2) * ratio, 9) for x in (high, low, close)
    ]
    return signals(*prices)


def shortlist(day, choices, *, days, keys, high, low, close, units):
    if days[-1].date() != day or not days.is_unique or not days.is_monotonic_increasing:
        raise ValueError("Wrong price window")
    idx = keys.get_indexer([p["key"] for p in choices])
    if min(idx) < 0:
        raise ValueError("Unknown instrument")
    calendar = days[-WINDOW:]
    hits = evaluate(calendar, *(a[-WINDOW:, idx] for a in (high, low, close, units)))
    return [
        dict(
            choices[k],
            pivot_day=str(calendar[p].date()),
            confirmed=str(calendar[p + INTERNAL].date()),
            prior_break=str(calendar[b].date()),
            level=level,
        )
        for k, (p, b, level) in hits.items()
    ]


def strong_levels(high, low, close):
    """Single-symbol swing bias and trailing level known AFTER each close.

    A bullish break protects the trailing low. A bearish break protects
    the trailing high. Until the first break neither extreme is strong.
    """
    hi = lo = top = bottom = None
    used_hi = used_lo = False
    bias = 0
    for t, (p, sh, sl) in enumerate(_pivots(high[:, None], low[:, None], SWING)):
        if top is not None:
            top = max(top, high[t])
        if bottom is not None:
            bottom = min(bottom, low[t])
        below = hi is not None and close[t - 1] <= hi
        above = lo is not None and close[t - 1] >= lo
        if sh[0]:
            hi = top = high[p]
            used_hi = False
        if sl[0]:
            lo = bottom = low[p]
            used_lo = False
        if below and not used_hi and close[t] > hi:
            used_hi = True
            bias = 1
        if above and not used_lo and close[t] < lo:
            used_lo = True
            bias = -1
        level = bottom if bias == 1 else top if bias == -1 else None
        yield (bias, float(level)) if level is not None else (0, None)


def reversal(times, high, low, close):
    """Signal only on the latest bar. Touch the prior level, then confirm."""
    high, low, close = (np.asarray(a, dtype=float) for a in (high, low, close))
    if len(times) != WINDOW or any(x.shape != (WINDOW,) for x in (high, low, close)):
        raise ValueError("Expected one complete instrument")
    if not np.all(np.isfinite(high) & (high >= close) & (close >= low) & (low > 0)):
        raise ValueError("Invalid candles")
    path = list(strong_levels(high, low, close))
    bias, level = path[-1]
    info = dict(bias=bias, current_level=level)
    if not bias:
        return info
    # Use only a level already established before the rejection candle.
    # Neither a new extreme nor a CHoCH alone is an entry.
    for t in range(WINDOW - 1, WINDOW - 4, -1):
        if times[t].date() != times[-1].date() or path[t - 1][0] != bias:
            break
        prior = path[t - 1][1]
        if bias == 1:
            rejected = low[t] <= prior and min(close[t:]) > prior
        else:
            rejected = high[t] >= prior and max(close[t:]) < prior
        if not rejected:
            continue
        hits = signals(high[:, None], low[:, None], close[:, None], bearish=bias == -1)
        if 0 in hits:
            p, prev, broken = hits[0]
            info.update(
                kind="CE" if bias == 1 else "PE",
                level=prior,
                touch=times[t].isoformat(),
                pivot=times[p].isoformat(),
                previous=times[prev].isoformat(),
                broken=broken,
            )
        break
    return info
