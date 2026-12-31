"""Frozen cash swing comparison, isolated from the three model portfolios."""

from copy import deepcopy
from datetime import date
from math import floor, isfinite

import pandas as pd

from services.portfolio import BUY, SELL, CAPITAL, SLIP, following

RULES = ("Rank only", "Pullback")
SMC = "SMC reversal"
SALE_FEE = 15.93


def blank():
    return dict(
        cash=CAPITAL, held={}, plan=[], through=None, daily=[], closed=[], skipped=[]
    )


def candidate(row, rank, closes, opening, changed):
    price = float(row["close"])
    atr = price * float(row["atr"])
    if not (isfinite(atr) and 0 < atr < price / 2):
        return None
    a, b, c, d = closes
    reversal = not changed and a > b > c and opening > 0 and d > opening and d > c
    return dict(
        key=str(row["key"]),
        symbol=str(row["symbol"]),
        price=price,
        atr=atr,
        rank=int(rank),
        reversal=bool(reversal),
    )


def select(history, events, ranked, index):
    if not index[0] > index[2]:
        return []
    recent = sorted(history.date.unique())[-4:]
    frame = history[
        history.date.isin(recent) & history.key.isin([r["key"] for r in ranked[:60]])
    ]
    by_key = {k: g.sort_values("date") for k, g in frame.groupby("key")}
    changed = {
        k
        for t in recent[1:]
        for k, v in events.get(pd.Timestamp(t).date(), {}).items()
        if v["factor"] != 1 or v["blocked"]
    }
    out = []
    for rank, row in enumerate(ranked[:60], 1):
        g = by_key.get(row["key"])
        if g is None or len(g) != 4 or g.date.nunique() != 4:
            continue
        item = candidate(
            row, rank, g.close.tolist(), float(g.open.iloc[-1]), row["key"] in changed
        )
        if item:
            out.append(item)
    return out


def size(plan, opening, cash=CAPITAL, slip=SLIP, *, wide=False):
    """Risk includes buy and sell charges, slippage and the per-disposal fee."""
    if (
        not isfinite(opening)
        or opening <= 0
        or abs(opening - plan["price"]) > 0.5 * plan["atr"]
    ):
        return None
    entry = opening * (1 + slip)
    stop = entry - (3 if wide else 1.5) * plan["atr"]
    buy = entry * (1 + BUY)
    sell = (1 - slip) * (1 - SELL)
    unit = buy - stop * sell
    qty = floor(min(min(cash, 25000) / buy, (1250 - SALE_FEE) / unit))
    if qty < 1 or stop <= 0:
        return None
    cost = qty * buy
    risk = qty * unit + SALE_FEE
    target = (cost + 2 * risk + SALE_FEE) / (qty * sell)
    return dict(
        entry=entry, cost=cost, qty=qty, stop=stop, target=target, risk=risk, sessions=0
    )


def valid(bar):
    if not bar or not all(
        isfinite(bar[k]) and bar[k] > 0 for k in ("open", "low", "high", "close")
    ):
        return False
    return bar["low"] <= min(bar["open"], bar["close"]) and bar["high"] >= max(
        bar["open"], bar["close"]
    )


def exit_price(h, bar, *, wide=False):
    if bar["open"] <= h["stop"]:
        return bar["open"], "Gap below stop", False
    if bar["open"] >= h["target"]:
        return h["target"], "Opened above target", False
    if bar["low"] <= h["stop"]:
        return h["stop"], "Stop", bar["high"] >= h["target"]
    if bar["high"] >= h["target"]:
        return h["target"], "Target", False
    if h["sessions"] >= (30 if wide else 10):
        return bar["close"], "30th close" if wide else "10th close", False
    return None, None, False


def advance(book, rule, day, bars, actions, choices, due, slip=SLIP, *, wide=False):
    """Settle only saved plans. None for choices means the review was missed."""
    stamp = day.isoformat()
    if rule not in (*RULES, SMC) or (book["through"] and stamp <= book["through"]):
        raise ValueError("Unexpected swing session")
    for k, h in book["held"].items():
        event = actions.get(k, {})
        factor = event.get("factor", 1.0)
        if (
            not valid(bars.get(k))
            or event.get("blocked")
            or not isfinite(factor)
            or factor <= 0
        ):
            raise ValueError("Check held security")
        ratio = bars[k]["open"] * factor / h["mark"]
        if not 0.65 <= ratio <= 1.4:
            raise ValueError("Check share units")
        if factor != 1:
            h["qty"] = floor(h["qty"] * factor + 1e-8)
            if h["qty"] < 1:
                raise ValueError("Review fractional holdings")
            h["stop"] /= factor
            h["target"] /= factor
    for p in book["plan"]:
        key = p["key"]
        if p["due"] != stamp or key in book["held"] or len(book["held"]) >= 10:
            raise ValueError("Check saved plan")
        bar = bars.get(key)
        event = actions.get(key, {})
        if event.get("blocked") or event.get("factor", 1.0) != 1:
            reason = "Share event"
        elif not bar or not isfinite(bar["open"]) or bar["open"] <= 0:
            reason = "No opening print"
        else:
            details = size(p, bar["open"], book["cash"], slip, wide=wide)
            if details:
                if not valid(bar):
                    raise ValueError("Incomplete bar after entry")
                book["held"][key] = dict(**p, **details)
                book["cash"] -= details["cost"]
                continue
            reason = "Opening gap or size limit"
        book["skipped"].append(dict(**p, reason=reason))
    for k, h in list(book["held"].items()):
        bar = bars[k]
        h["sessions"] += 1
        h["mark"] = bar["close"]
        price, reason, ambiguous = exit_price(h, bar, wide=wide)
        if price is not None:
            sale = price * (1 - slip)
            proceeds = sale * h["qty"] * (1 - SELL) - SALE_FEE
            book["cash"] += proceeds
            book["closed"].append(
                dict(
                    **h,
                    end=stamp,
                    exit=sale,
                    reason=reason,
                    ambiguous=bool(ambiguous),
                    net=proceeds - h["cost"]
                )
            )
            del book["held"][k]
    invested = sum(h["qty"] * h["mark"] for h in book["held"].values())
    nav = book["cash"] + invested
    book["daily"].append(
        dict(date=stamp, nav=nav, invested=invested, missed=choices is None)
    )
    book["through"] = stamp
    book["plan"] = []
    used = set(book["held"])
    for item in choices or []:
        if len(used) >= 10 or len(book["plan"]) >= 2:
            break
        if item["key"] in used or (rule == "Pullback" and not item["reversal"]):
            continue
        if rule == SMC and "level" not in item:
            continue
        used.add(item["key"])
        book["plan"].append(dict(**item, signal=stamp, due=due.isoformat()))


def update_cash(
    previous, day, history, events, index, ranked, *, wide=False, structure=None
):
    rules = (SMC,) if structure is not None else RULES
    accounts = deepcopy(previous or {})
    accounts.pop("error", None)
    if not accounts:
        accounts = {rule: blank() for rule in rules}
    last = accounts[rules[0]]["through"]
    if any(accounts[r]["through"] != last for r in rules) or (
        last and last > day.isoformat()
    ):
        raise ValueError("Mismatched cash swing reports")
    if last == day.isoformat():
        return accounts
    start = following(date.fromisoformat(last)) if last else day
    while start <= day:
        due = following(start)
        frame = history[history.date.eq(pd.Timestamp(start))]
        if len(frame) < 1000 or frame.key.duplicated().any():
            raise ValueError("Missing cash session")
        bars = {
            r.key: dict(
                open=float(r.open),
                high=float(r.high),
                low=float(r.low),
                close=float(r.close),
            )
            for r in frame.itertuples()
        }
        choices = select(history, events, ranked, index) if start == day else None
        if structure is not None and choices:
            from services.smc import shortlist

            choices = shortlist(start, choices, **structure)
        for rule in rules:
            advance(
                accounts[rule],
                rule,
                start,
                bars,
                events.get(start, {}),
                choices,
                due,
                wide=wide,
            )
        start = due
    return accounts


def drawdown(book):
    peak = CAPITAL
    worst = 0.0
    for row in book["daily"]:
        peak = max(peak, row["nav"])
        worst = min(worst, row["nav"] / peak - 1)
    return worst


def update_trial(previous, day, history, events, index, ranked):
    """Four fresh accounts. Commit a complete comparison or leave all four intact."""
    old = previous or {}
    books = {
        name: update_cash(
            old.get(name),
            day,
            history,
            events,
            index,
            ranked,
            wide=(name == "30 sessions"),
        )
        for name in ("10 sessions", "30 sessions")
    }
    paths = [
        [x["date"] for x in account["daily"]]
        for arm in books.values()
        for account in arm.values()
    ]
    if not all(p == paths[0] for p in paths):
        raise ValueError("Unmatched trial dates")
    return books


def consistency(book):
    nav = [CAPITAL] + [x["nav"] for x in book["daily"]]
    changes = [end / start - 1 for start, end in zip(nav, nav[63:])]
    return {
        "Return %": round(100 * (nav[-1] / CAPITAL - 1), 2),
        "Drawdown %": round(100 * drawdown(book), 2),
        "Closed": len(book["closed"]),
        "Windows": len(changes),
        "Positive windows %": (
            round(100 * sum(x > 0 for x in changes) / len(changes), 1)
            if changes
            else None
        ),
        "Worst window %": round(100 * min(changes), 2) if changes else None,
    }
