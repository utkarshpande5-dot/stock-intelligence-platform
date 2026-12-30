"""Fixed v3 paper rules. No order routing, credentials or learned inputs."""

from datetime import date, timedelta
from math import floor, isfinite
from copy import deepcopy

CAPITAL = 500_000.0
BOOKS = {
    "monthly": "Monthly momentum",
    "monthly_mix": "Monthly with risk controls",
    "weekly": "Weekly momentum",
}
BUY = 0.001 + 0.00015 + (0.0000307 + 0.000001) * 1.18
SELL = BUY - 0.00015
SLIP = 0.001
# NSE/CMTR/78111. 29 October is a special session. Require a published close.
CLOSED = set(
    "2027-01-26 2027-03-10 2027-03-22 2027-03-26 2027-04-14 2027-04-15 2027-04-19 2027-05-17 2027-06-16".split()
)


def session(d):
    if d < date(2026, 12, 29) or d > date(2028, 1, 3):
        raise ValueError("Refresh exchange calendar")
    return d.weekday() < 5 and d.isoformat() not in CLOSED


def following(d):
    d += timedelta(days=1)
    while not session(d):
        d += timedelta(days=1)
    return d


def review(name, d):
    next_day = following(d)
    return (
        d.isocalendar()[:2] != next_day.isocalendar()[:2]
        if name == "weekly"
        else d.month != next_day.month
    )


def upcoming(name, d):
    while not session(d) or not review(name, d):
        d += timedelta(days=1)
    return d


def account():
    return dict(
        cash=CAPITAL,
        holdings={},
        plan=None,
        trades=[],
        daily=[],
        pause=0,
        high=CAPITAL,
        gains=0.0,
        carry=0.0,
        paid=0.0,
        dividends=0.0,
        peak=CAPITAL,
        max_dd=0.0,
    )


def reserve(b):
    return 0.2 * max(0, b["gains"] - b["carry"])


def make_plan(name, b, day, ranked, index, nav, brake=False):
    price, fast, slow = index
    mix = name == "monthly_mix"
    slots = (
        0 if brake or price <= slow else (10 if mix and not price > fast > slow else 20)
    )
    held = b["holdings"]
    keep = [r["key"] for r in ranked[:60] if r["key"] in held][:slots]
    sells = sorted(set(held) - set(keep))
    buys = []
    room = slots - len(keep)
    if room:
        for n, r in enumerate(ranked, 1):
            if r["key"] in held:
                continue
            weight = (
                min(0.0625, max(0.025, 0.0015 / max(0.00001, r["atr"])))
                if mix
                else 0.05
            )
            qty = floor(nav * weight / r["close"])
            if qty > 0:
                buys.append(
                    dict(
                        key=r["key"],
                        symbol=r["symbol"],
                        rank=n,
                        qty=qty,
                        price=r["close"],
                        backup=len(buys) >= room,
                    )
                )
            if len(buys) >= room + 5:
                break
    return dict(
        signal=day.isoformat(),
        due=following(day).isoformat(),
        slots=slots,
        buys=buys,
        sells=sells,
        reason=(
            "12% drawdown"
            if brake
            else (
                "Index below or at 200-day average"
                if slots == 0
                else "Scheduled review"
            )
        ),
    )


def advance(b, name, d, quotes, actions, index=None, ranked=None, live=True):
    """One confirmed session. Opening fills consume only immutable prior plans.
    A delayed run can settle a plan and mark the book but cannot invent a review.
    """
    day = d.isoformat()
    hist = b["daily"]
    if hist:
        last = date.fromisoformat(hist[-1]["date"])
        if d <= last:
            return
        if d != following(last):
            raise ValueError("Missing market session")
    if not session(d):
        raise ValueError("Unexpected market session")
    held = b["holdings"]
    pending = b["plan"]

    def log(kind, sym, qty=0, price=None, cost=0.0, amount=0.0, **extra):
        b["trades"].append(
            dict(
                date=day,
                event=kind,
                symbol=sym,
                shares=qty,
                price=price,
                fees=cost,
                cash_change=amount,
                **extra,
            )
        )

    for k, h in held.items():
        a = actions.get(k, {})
        if a.get("review") or a.get("blocked"):
            raise ValueError("Review corporate action on an open position")
        if k in quotes and h["mark"] > 0:
            gap = quotes[k]["open"] * a.get("factor", 1.0) / h["mark"]
            if gap < 0.65 or gap > 1.4:
                raise ValueError("Unexplained opening gap on an open position")
        if k not in quotes:
            raise ValueError("Unpriced holding")
        div = a.get("dividend", 0.0)
        if div:
            credit = h["shares"] * div
            b["dividends"] += credit
            b["cash"] += credit
            log("Dividend", h["symbol"], h["shares"], div, amount=credit)
        factor = a.get("factor", 1.0)
        if factor != 1:
            qty = floor(h["shares"] * factor + 1e-7)
            if qty <= 0:
                raise ValueError("Fractional position")
            h["shares"] = qty
            log("Share change", h["symbol"], qty, factor=factor)
        h["symbol"] = quotes[k]["symbol"]
    if pending:
        if pending["due"] != day:
            raise ValueError("Wrong execution date")
        sig = pending["signal"]
        for k in pending["sells"]:
            h = held.pop(k)
            price = quotes[k]["open"] * (1 - SLIP)
            if not isfinite(price) or price <= 0:
                raise ValueError("No confirmed exit price")
            gross = h["shares"] * price
            proceeds = max(0.0, gross * (1 - SELL) - 15.93)
            profit = proceeds - h["cost"]
            b["cash"] += proceeds
            b["gains"] += profit + 0.001 * (gross + h["gross"])
            log(
                "Sell",
                h["symbol"],
                h["shares"],
                price,
                gross - proceeds,
                proceeds,
                signal=sig,
                entry=h["entry"],
                entry_price=h["entry_price"],
                realised=profit,
                reason=pending["reason"],
            )
        for order in pending["buys"]:
            if len(held) >= pending["slots"]:
                break
            k = order["key"]
            a = actions.get(k, {})
            q = quotes.get(k)
            if (
                not q
                or not isfinite(q["open"])
                or q["open"] <= 0
                or a.get("blocked")
                or not 0.65 <= q["open"] * a.get("factor", 1.0) / order["price"] <= 1.4
            ):
                log(
                    "Skipped",
                    order["symbol"],
                    signal=sig,
                    reason="Missing open, unusual gap or corporate action",
                )
                continue
            price = q["open"] * (1 + SLIP)
            qty = min(
                floor(order["qty"] * a.get("factor", 1.0) + 1e-7),
                floor((b["cash"] - reserve(b)) / (price * (1 + BUY))),
            )
            if qty <= 0:
                log(
                    "Skipped",
                    order["symbol"],
                    signal=sig,
                    reason="Insufficient free cash",
                )
                continue
            if k in held:
                raise ValueError("Duplicate position")
            gross = qty * price
            total = gross * (1 + BUY)
            held[k] = dict(
                symbol=q["symbol"],
                entry=day,
                entry_price=price,
                shares=qty,
                cost=total,
                gross=gross,
                signal=sig,
                rank=order["rank"],
            )
            b["cash"] -= total
            log(
                "Buy",
                q["symbol"],
                qty,
                price,
                total - gross,
                -total,
                signal=sig,
                rank=order["rank"],
            )
        b["plan"] = None
    for k, h in held.items():
        h["mark"] = quotes[k]["close"]
        if not isfinite(h["mark"]) or h["mark"] <= 0:
            raise ValueError("Invalid valuation")
    if d.month == 3 and following(d).month == 4:
        tax = reserve(b)
        if tax:
            log("Model tax", "", amount=-tax)
        b["cash"] -= tax
        b["paid"] += tax
        b["carry"] = max(0.0, b["carry"] - b["gains"])
        b["gains"] = 0.0
    market = sum(h["shares"] * h["mark"] for h in held.values())
    nav = b["cash"] + market
    if not isfinite(nav) or b["cash"] - reserve(b) < -0.005 or len(held) > 20:
        raise ValueError("Cash or exposure violation")
    b["peak"] = max(b["peak"], nav)
    dd = 1 - nav / b["peak"]
    b["max_dd"] = max(dd, b["max_dd"])
    if b["pause"]:
        b["pause"] -= 1
        if not b["pause"]:
            b["high"] = nav
    b["high"] = max(b["high"], nav)
    note = ""
    if name == "monthly_mix" and not b["pause"] and nav <= b["high"] * 0.88 and live:
        b["pause"] = 20
        b["plan"] = make_plan(name, b, d, [], index, nav, True)
    elif review(name, d) and not b["pause"]:
        if live:
            b["plan"] = make_plan(name, b, d, ranked, index, nav)
        else:
            note = "Review missed"
    if not live:
        note = note or "Late mark only"
    hist.append(
        dict(
            date=day,
            nav=nav,
            change=nav - (hist[-1]["nav"] if hist else CAPITAL),
            cash=b["cash"],
            reserve=reserve(b),
            invested=market,
            positions=len(held),
            drawdown=dd,
            pause=b["pause"],
            note=note or (b["plan"] or {}).get("reason", ""),
        )
    )


def update(prior, days, current, prices, events, index, ranked):
    if prior is None:
        books = {k: account() for k in BOOKS}
    else:
        if set(prior) != set(BOOKS):
            raise ValueError("Book mismatch")
        books = deepcopy(prior)
    for day in days:
        for name, b in books.items():
            advance(
                b,
                name,
                day,
                prices[day],
                events.get(day, {}),
                index,
                ranked,
                day == current,
            )
    return books


def statistics(book, tri):
    hist = book["daily"]
    first, last = hist[0]["date"], hist[-1]["date"]
    elapsed = (date.fromisoformat(last) - date.fromisoformat(first)).days
    years = elapsed / 365.25
    ratio = hist[-1]["nav"] / CAPITAL
    benchmark = tri[last] / tri[first] if tri.get(first) and tri.get(last) else None
    return dict(
        total=ratio - 1,
        benchmark=None if benchmark is None else benchmark - 1,
        cagr=ratio ** (1 / years) - 1 if elapsed >= 365 else None,
        excess=(
            ratio ** (1 / years) - benchmark ** (1 / years)
            if elapsed >= 365 and benchmark is not None
            else None
        ),
        drawdown=book["max_dd"],
    )
