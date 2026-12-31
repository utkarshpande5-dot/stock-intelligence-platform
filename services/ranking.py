"""Recreate the v3 cross-section from raw NSE quotes, including special sessions."""

import numpy as np
import pandas as pd
import re


def assemble(history, seed, events, *, structure=None):
    days = pd.DatetimeIndex(sorted(history.date.unique()))
    keys = pd.Index(sorted(history.key.unique()))
    if history.duplicated(["date", "key"]).any() or len(days) < 253:
        raise ValueError("Ambiguous price matrix")
    i, j = days.get_indexer(history.date), keys.get_indexer(history.key)
    turnover = np.full((len(days), len(keys)), np.nan, "f")
    turnover[i, j] = history.close * history.volume
    turnover = pd.DataFrame(turnover)
    top = (
        turnover.rolling(126, min_periods=100).median().rank(axis=1, ascending=False)
        <= 500
    )
    liquid = top & (turnover.rolling(20).mean() >= 15e7)
    keep = top.any(axis=0).to_numpy()
    keys = keys[keep]
    liquid = liquid.to_numpy()[:, keep]
    h = history.loc[history.key.isin(keys)]
    i, j = days.get_indexer(h.date), keys.get_indexer(h.key)
    shape = (len(days), len(keys))
    op, hi, lo, cl = np.full((4, *shape), np.nan, "f")
    op[i, j] = h.open.where(h.open > 0)
    hi[i, j] = h.high.where(h.high > 0)
    lo[i, j] = h.low.where(h.low > 0)
    cl[i, j] = h.close
    eq = np.zeros(shape, bool)
    eq[i, j] = h.series.eq("EQ")
    unit = np.ones(shape)
    flagged = np.zeros(shape, bool)
    applied = {}
    symbols = {
        (r.date, r.symbol): r.key
        for r in h.loc[
            h.date.isin(pd.to_datetime(seed.ex_date)), ["date", "symbol", "key"]
        ].itertuples(index=False)
    }
    for row in seed.itertuples():
        d = pd.Timestamp(row.ex_date)
        if (
            pd.isna(d)
            or d > pd.Timestamp("2026-10-30")
            or row.type in ("dividend", "buyback")
        ):
            continue
        t = days.searchsorted(d)
        if t >= len(days) or (days[t] - d).days > 5:
            continue
        k = str(row.isin)[:9]
        j = keys.get_loc(k) if k in keys else -1
        if j < 0 or not np.isfinite(cl[t, j]):
            k = symbols.get((days[t], row.symbol))
            if k not in keys:
                continue
            j = keys.get_loc(k)
        if row.type in ("rights", "merger", "demerger"):
            flagged[t, j] = True
        changes = {}
        if row.type == "split" and row.face_value_to > 0 and row.face_value_from > 0:
            changes["split"] = row.face_value_from / row.face_value_to
        m = re.search(r"bonus[^0-9]{0,12}(\d+)\s*:\s*(\d+)", str(row.raw_subject), re.I)
        if m and int(m[2]):
            changes["bonus"] = 1 + int(m[1]) / int(m[2])
        elif row.type == "bonus" and row.ratio_den > 0:
            changes["bonus"] = 1 + row.ratio_num / row.ratio_den
        for kind, f in changes.items():
            tag = t, j, kind
            if tag in applied:
                if abs(applied[tag] - f) > 1e-5:
                    flagged[t, j] = True
            elif np.isfinite(f) and f > 0:
                unit[t, j] *= f
                applied[tag] = f
    for d, k in [("2026-04-30", "INE205A01"), ("2026-10-08", "INE458B01")]:
        if k in keys and pd.Timestamp(d) in days:
            flagged[days.get_loc(d), keys.get_loc(k)] = True
    for d, group in events.items():
        if pd.Timestamp(d) not in days:
            continue
        t = days.get_loc(pd.Timestamp(d))
        for k, a in group.items():
            if k not in keys:
                continue
            j = keys.get_loc(k)
            unit[t, j] = a["factor"]
            flagged[t, j] |= a["blocked"]
    gaps = op[1:] * unit[1:] / cl[:-1]
    flagged[1:] |= (gaps < 0.65) | (gaps > 1.40)
    unit = unit.cumprod(0)
    adj = pd.DataFrame(cl * unit)
    prev = adj.shift()
    tr = np.maximum(
        (hi - lo) * unit, np.maximum(abs(hi * unit - prev), abs(lo * unit - prev))
    )
    atr = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() / adj
    allowed = pd.DataFrame(flagged).rolling(252, min_periods=1).max().eq(0)
    sd = adj.pct_change(fill_method=None).rolling(252).std()
    score = (
        (adj / adj.shift(126) - 1) / np.sqrt(126)
        + (adj / adj.shift(252) - 1) / np.sqrt(252)
    ) / (2 * sd)
    base = (
        liquid
        & eq
        & (cl >= 80)
        & (atr.to_numpy() <= 0.055)
        & (atr.to_numpy() >= 0)
        & allowed.to_numpy()
    )
    eligible = (
        base
        & np.isfinite(score.to_numpy())
        & (adj > adj.rolling(200).mean()).to_numpy()
    )
    names = h.loc[h.date == days[-1]].set_index("key")
    vals = score.to_numpy()[-1].astype("f")
    ids = np.flatnonzero(eligible[-1])
    order = ids[np.argsort(-vals[ids], kind="stable")]
    ranked = [
        dict(
            key=keys[j],
            symbol=names.at[keys[j], "symbol"],
            close=float(names.at[keys[j], "close"]),
            score=float(vals[j]),
            atr=float(atr.iat[-1, j]),
        )
        for j in order
    ]
    if structure is not None:
        # Reuse only data already known at this close, in matching share units.
        structure.update(days=days, keys=keys, high=hi, low=lo, close=cl, units=unit)
    panel = dict(
        days=days, close=adj, opens=op * unit, base=base, flags=flagged, atr=atr
    )
    return ranked, panel


def day_quotes(history, days):
    out = {}
    for d in days:
        frame = history.loc[history.date.eq(pd.Timestamp(d))]
        if len(frame) < 1000:
            raise ValueError("Missing session")
        out[d] = {
            r.key: dict(symbol=r.symbol, open=float(r.open), close=float(r.close))
            for r in frame.itertuples()
        }
    return out
