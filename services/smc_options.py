"""Observed intraday option test. The signal comes from the underlying NSE stock."""

from datetime import date, datetime, time, timedelta
from math import isfinite
from time import monotonic

from services import fyers, live_paper as lp, option_quotes as oq, options as o, smc
from services.portfolio import following

BAR = timedelta(minutes=5)
ENTRY_SECONDS = 90


def read_chart(candles, boundary):
    """Validate timestamps, prices and full 5-minute bars. Never fill a gap."""
    rows = []
    for row in candles:
        stamp = datetime.fromtimestamp(int(row[0]), fyers.IST)
        if stamp >= boundary or not time(9, 15) <= stamp.time() < time(15, 30):
            continue
        if stamp.minute % 5 or stamp.second or stamp.weekday() >= 5:
            raise ValueError("Unexpected candle time")
        rows.append((stamp, *map(float, row[1:5])))
    rows = rows[-smc.WINDOW :]
    if len(rows) != smc.WINDOW or rows[-1][0] + BAR != boundary:
        raise ValueError("Missing completed bar")
    prior = None
    for stamp, op, hi, lo, cl in rows:
        if not all(isfinite(x) for x in (op, hi, lo, cl)) or not (
            0 < lo <= min(op, cl) <= max(op, cl) <= hi
        ):
            raise ValueError("Invalid bar")
        if prior:
            if stamp.date() == prior[0].date():
                if stamp - prior[0] != BAR:
                    raise ValueError("Candle gap")
            elif (
                stamp <= prior[0]
                or (
                    prior[0].date() >= date(2026, 12, 28)
                    and following(prior[0].date()) != stamp.date()
                )
                or prior[0].time() != time(15, 25)
                or stamp.time() != time(9, 15)
                or not 0.65 <= op / prior[-1] <= 1.4
            ):
                raise ValueError("Session gap or unit change")
        prior = (stamp, cl)
    times, _, high, low, close = zip(*rows)
    return dict(smc.reversal(times, high, low, close), close=close[-1])


def option_side(master, p, kind):
    """Require a unique NSE stock contract at the watchlist strike and expiry."""
    if not oq.match(master, p) or kind not in ("CE", "PE"):
        return None
    if kind == p["kind"]:
        token = p["token"]
    else:
        wanted = (p["symbol"], p["expiry"], p["strike"], kind, p["lot"])
        found = [key[0] for key, ref in master.items() if key[1:] == wanted and ref]
        if len(found) != 1:
            return None
        token = found[0]
    return dict(
        symbol=p["symbol"],
        expiry=p["expiry"],
        strike=p["strike"],
        lot=p["lot"],
        kind=kind,
        token=token,
        due=p["due"],
    )


def check_one(rotation, credentials, book, master, rows, now, clock=None):
    """At most one history request per tick and one per stock per bar."""
    if (
        rotation.paused
        or book.get("error")
        or not oq.active(now)
        or book.get("due") != now.date().isoformat()
    ):
        return False
    end = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0)
    if (
        end.time() < time(9, 20)
        or (now - end).total_seconds() < 5
        or monotonic() < rotation.next_history
    ):
        return False
    for p in book["plan"]:
        symbol = p["symbol"]
        if p["due"] != book["due"] or rotation.charts.get(symbol, {}).get("end") == end:
            continue
        if any(
            r["due"] == book["due"] and r["symbol"] == symbol and "leg" in r
            for r in rows
        ):
            if symbol in rotation.charts:
                rotation.charts[symbol]["state"] = "Daily entry used"
            continue
        record = rotation.charts[symbol] = dict(end=end, state="Waiting")
        if not oq.match(master, p):
            record["state"] = "No contract match"
            continue
        rotation.next_history = monotonic() + 4.8
        try:
            data = fyers.five_minute(credentials, symbol, end)
            info = read_chart(data, end)
        except fyers.LimitReached:
            rotation.paused = True
            raise
        except PermissionError:
            raise
        except Exception:
            record["state"] = "Missing or invalid bars"
            return False
        record.update(info)
        if not info.get("kind"):
            record["state"] = (
                "Waiting for confirmation" if info["bias"] else "No strong level"
            )
            return False
        observed = clock() if clock else datetime.now(fyers.IST)
        if not 0 <= (observed - end).total_seconds() < ENTRY_SECONDS:
            record["state"] = "Signal too old"
            return False
        order = option_side(master, p, info["kind"])
        if not order:
            record["state"] = "Side unavailable"
            return False
        if any(
            r["due"] == book["due"]
            and r["symbol"] == symbol
            and r["signal"] == end.isoformat()
            for r in rows
        ):
            record["state"] = "Already recorded"
            return False
        record["state"] = "Confirmed"
        rows.append(
            dict(
                **order,
                signal=end.isoformat(),
                detected=observed.isoformat(),
                touch=info["touch"],
                pivot=info["pivot"],
                previous=info["previous"],
                level=info["level"],
                broken=info["broken"],
                stock=info["close"],
                ban=book.get("ban"),
                partial=False
            )
        )
        return True
    return False


def pending(rows, book, now):
    """A signal can only use the next fresh print within 90s of its close."""
    if (
        not oq.active(now)
        or book.get("error")
        or book.get("due") != now.date().isoformat()
    ):
        return []
    current = {
        (p["symbol"], p["expiry"], p["strike"], p["lot"], p["due"])
        for p in book["plan"]
    }
    return [
        r
        for r in rows
        if (r["symbol"], r["expiry"], r["strike"], r["lot"], r["due"]) in current
        and "skip" not in r
        and "net" not in r.get("leg", {})
        and (
            "leg" in r
            or 0
            <= (now - datetime.fromisoformat(r["signal"])).total_seconds()
            < ENTRY_SECONDS
        )
    ]


def observe(rows, book, token, quote, now):
    v = lp.fresh(quote, now)
    if not v:
        return False
    stamp, ltp = v[:2]
    for r in pending(rows, book, now):
        if token != r["token"] or stamp <= datetime.fromisoformat(
            r.get("last", r["detected"])
        ):
            continue
        leg = r.get("leg")
        if not leg:
            if any(
                x["due"] == r["due"] and x["symbol"] == r["symbol"] and "leg" in x
                for x in rows
            ):
                return False
            fill = o.up(ltp * (1 + o.SLIP))
            if ltp < 2 or fill * r["lot"] * (1 + o.BUY) + o.FLAT > o.LIMIT:
                r["skip"] = "Premium outside limits"
                return True
            r["leg"] = dict(
                entry=fill, lot=r["lot"], **o.levels(fill, r["lot"], "Intraday")
            )
            r.update(entered=now.isoformat(), entry_print=stamp.isoformat())
        else:
            if stamp <= datetime.fromisoformat(r["entered"]):
                return False
            if (now - datetime.fromisoformat(r["seen"])).total_seconds() > 90:
                r["partial"] = True
            if ltp <= leg["stop"] or ltp >= leg["target"]:
                o.finish(
                    leg,
                    min(ltp, leg["target"]),
                    now.date(),
                    "Stop" if ltp <= leg["stop"] else "Target",
                )
                leg["observed"] = now.isoformat()
                leg["trade_time"] = stamp.isoformat()
        r.update(last=stamp.isoformat(), seen=now.isoformat(), ltp=ltp)
        return True
    return False


def reconcile(rows, book, now):
    for r in rows:
        leg = r.get("leg")
        if not leg:
            if (
                now - datetime.fromisoformat(r["signal"])
            ).total_seconds() >= ENTRY_SECONDS:
                r.setdefault("skip", "No fresh premium in time")
            continue
        if "net" in leg or r["due"] > (book.get("through") or ""):
            continue
        if datetime.fromisoformat(r["seen"]).time() < time(15, 28, 30):
            r["partial"] = True
        marks = [
            x["close"]
            for x in book.get("closing_marks", {}).get(r["due"], [])
            if lp.identity(x) == lp.identity(r)
        ]
        if len(marks) == 1 and isfinite(marks[0]) and marks[0] > 0:
            o.finish(
                leg,
                marks[0],
                datetime.fromisoformat(r["signal"]).date(),
                "Official close",
            )
