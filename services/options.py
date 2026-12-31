"""Forward-only NSE stock option paper book. Contract prices are per share."""

from copy import deepcopy
from datetime import date, timedelta
from io import BytesIO
from math import ceil, floor
from zipfile import ZipFile
import re

import pandas as pd

from services.portfolio import following

STYLES = {"Intraday": (0.20, 1), "Swing": (0.30, 3)}
TICK = 0.05
SLIP = 0.005
BUY = 0.00003 + (0.0003553 + 0.000001) * 1.18
SELL = 0.0015 + (0.0003553 + 0.000001) * 1.18
FLAT = 20 * 1.18
LIMIT = 40000
COLS = (
    "TradDt Sgmt Src FinInstrmTp FinInstrmId TckrSymb FininstrmActlXpryDt "
    "StrkPric OptnTp OpnPric HghPric LwPric ClsPric UndrlygPric OpnIntrst "
    "TtlTradgVol TtlNbOfTxsExctd NewBrdLotQty"
).split()
KEYS = ["symbol", "expiry", "strike", "kind"]


def up(x):
    return round(ceil(x / TICK - 1e-9) * TICK, 2)


def down(x):
    return round(floor(x / TICK + 1e-9) * TICK, 2)


def pnl(entry, price, lot):
    gross = lot * (price - entry)
    charges = 2 * FLAT + lot * (entry * BUY + price * SELL)
    return dict(
        gross=round(gross, 2), costs=round(charges, 2), net=round(gross - charges, 2)
    )


def levels(entry, lot, style):
    loss, sessions = STYLES[style]
    stop = down(entry * (1 - loss))
    risk = -pnl(entry, down(stop * (1 - SLIP)), lot)["net"]
    sale = (2 * risk + 2 * FLAT + entry * lot * (1 + BUY)) / (lot * (1 - SELL))
    target = up(up(sale) / (1 - SLIP))
    return dict(stop=stop, target=target, risk=risk, sessions=sessions)


def contract(row):
    return tuple(row[k] for k in KEYS)


def read_fo(blob, day):
    with ZipFile(BytesIO(blob)) as z:
        (item,) = [i for i in z.infolist() if i.filename.lower().endswith(".csv")]
        if item.file_size > 40_000_000:
            raise ValueError("Oversized derivatives file")
        frame = pd.read_csv(BytesIO(z.read(item)), usecols=COLS, low_memory=False)
    f = frame.loc[frame.FinInstrmTp.eq("STO"), COLS].copy()
    f.columns = (
        "day segment source type token symbol expiry strike kind open high "
        "low close spot oi volume trades lot"
    ).split()
    if (
        f.symbol.nunique() < 100
        or not f.day.eq(day.isoformat()).all()
        or not f.source.eq("NSE").all()
        or not f.segment.eq("FO").all()
        or not f.kind.isin(["CE", "PE"]).all()
        or f.duplicated(KEYS).any()
        or f.token.duplicated().any()
        or f[KEYS].isna().any().any()
    ):
        raise ValueError("Wrong, incomplete or ambiguous derivatives file")
    for field in "strike open high low close spot oi volume trades lot".split():
        f[field] = pd.to_numeric(f[field], errors="coerce")
    f = f.replace([float("inf"), -float("inf")], float("nan")).dropna()
    traded = f.loc[
        (f.volume > 0)
        & (f.trades > 0)
        & (f.lot > 0)
        & (f.lot % 1 == 0)
        & (f.low > 0)
        & (f.high >= f.open)
        & (f.low <= f.open)
        & (f.low <= f.close)
        & (f.close <= f.high)
        & (f.strike > 0)
    ].copy()
    if traded.empty:
        raise ValueError("No usable stock option prices")
    return traded


def ban_list(raw, day):
    rows = [s.strip() for s in raw.decode("utf-8-sig").splitlines() if s.strip()]
    if (
        not rows
        or rows[0].upper().rstrip(": ").strip()
        != ("Securities in Ban For Trade Date " + day.strftime("%d-%b-%Y")).upper()
    ):
        return None
    banned = set()
    for i, line in enumerate(rows[1:], 1):
        if line.upper() in ("NIL", "NONE", "1,NIL") and len(rows) == 2:
            return set()
        match = re.fullmatch(r"(\d+)\s*,\s*([A-Z0-9&.\-]+)", line.upper())
        if not match or int(match[1]) != i:
            return None
        banned.add(match[2])
    return banned if banned else None


def shortlist(cash, chain, day, blocked):
    """Use only day D's completed prices and liquidity for D+1."""
    due = following(day)
    safe = following(following(due)) + timedelta(days=7)
    f = chain.loc[
        (chain.expiry >= safe.isoformat())
        & (chain.oi >= 100 * chain.lot)
        & (chain.volume >= 100)
        & (chain.trades >= 50)
        & (chain.close >= 2)
    ].copy()
    c = cash.loc[
        (cash.date == pd.Timestamp(day))
        & (cash.series == "EQ")
        & (cash.volume * cash.close >= 15e7)
        & (cash.open > 0)
        & (cash.high > cash.low)
    ].drop_duplicates("symbol", keep=False)
    c = c.loc[~c.symbol.isin(blocked)]
    change = c.close / c.open - 1
    loc = (c.close - c.low) / (c.high - c.low)
    c = c.assign(move=change, kind=change.map(lambda x: "CE" if x > 0 else "PE"))
    c = c.loc[
        change.abs().between(0.005, 0.05)
        & (((change > 0) & (loc >= 0.75)) | ((change < 0) & (loc <= 0.25)))
    ]
    f = f.merge(
        c[["symbol", "isin", "move", "kind", "close"]].rename(
            columns={"close": "stock"}
        ),
        on=["symbol", "kind"],
    )
    f["distance"] = (f.strike / f.stock - 1).abs()
    f = f.loc[(f.distance <= 0.03) & ((f.spot / f.stock - 1).abs() <= 0.01)]
    f = f.sort_values(
        ["symbol", "expiry", "distance", "volume", "strike"],
        ascending=[True, True, True, False, True],
    ).drop_duplicates("symbol")
    choices = []
    for r in f.sort_values(["volume", "symbol"], ascending=[False, True]).itertuples():
        if sum(p["kind"] == r.kind for p in choices) >= 2:
            continue
        trigger = up(r.high + TICK)
        maximum = down(trigger * 1.03)
        cap = up(maximum * (1 + SLIP)) * r.lot
        if cap * (1 + BUY) + FLAT > LIMIT:
            continue
        choices.append(
            dict(
                symbol=r.symbol,
                isin=r.isin,
                kind=r.kind,
                expiry=r.expiry,
                strike=float(r.strike),
                lot=int(r.lot),
                token=str(int(r.token)),
                trigger=trigger,
                maximum=maximum,
                move=round(r.move * 100, 2),
                volume=int(r.volume),
                due=due.isoformat(),
            )
        )
    return choices


def blank():
    return dict(
        plan=[], pairs=[], skipped=[], daily=[], through=None, due=None, ban=None
    )


def entry_price(plan, opening, high):
    if opening > plan["maximum"]:
        return None, "Opening gap"
    if high < plan["trigger"]:
        return None, "Trigger not reached"
    return up(max(plan["trigger"], opening) * (1 + SLIP)), "Triggered"


def settle(leg, bar, day, entry_trigger=None):
    if "net" in leg:
        return
    leg["held"] += 1
    leg["mark"] = float(bar.close)
    price = None
    if entry_trigger is None and bar.open <= leg["stop"]:
        price, reason = bar.open, "Gap below stop"
    elif entry_trigger is None and bar.open >= leg["target"]:
        price, reason = leg["target"], "Opened above target"
    elif bar.low <= leg["stop"]:
        price, reason = leg["stop"], "Stop"
        if bar.high >= leg["target"] or (
            entry_trigger is not None and bar.open < entry_trigger
        ):
            leg["ambiguous"] = True
    elif bar.high >= leg["target"]:
        price, reason = leg["target"], "Target"
    elif leg["held"] >= leg["sessions"]:
        price, reason = bar.close, "Official close"
    if price is not None:
        finish(leg, price, day, reason)


def finish(leg, price, day, reason):
    # Keep the exchange closing price exact. Model exit friction separately.
    fill = float(price) if reason == "Official close" else down(price * (1 - SLIP))
    result = pnl(leg["entry"], fill, leg["lot"])
    friction = round(fill * leg["lot"] * SLIP, 2) if reason == "Official close" else 0
    leg.update(result)
    leg.update(
        exit=fill,
        reason=reason,
        end=day.isoformat(),
        close_friction=friction,
        net=round(result["net"] - friction, 2),
    )


def settle_day(book, day, chain):
    stamp = day.isoformat()
    if book["through"] and following(date.fromisoformat(book["through"])) != day:
        raise ValueError("Non-consecutive option session")
    lookup = {tuple(getattr(r, k) for k in KEYS): r for r in chain.itertuples()}

    def quote(p):
        b = lookup.get(contract(p))
        if b is None or b.lot != p["lot"] or str(int(b.token)) != p["token"]:
            raise ValueError("Contract missing or adjusted")
        return b

    # Save the first and third official closes for the independent observed
    # fills. A daily-bar position can exit before the live paper position.
    pending = book.get("awaiting_marks", []) + book["plan"]
    book["awaiting_marks"] = []
    marks = book.setdefault("closing_marks", {})
    for plan in pending:
        last = following(following(date.fromisoformat(plan["due"])))
        if day < last:
            book["awaiting_marks"].append(plan)
        if stamp == plan["due"] or day == last:
            try:
                close = float(quote(plan).close)
            except ValueError:
                # Missing carry marks cannot invalidate unrelated accounts.
                continue
            marks.setdefault(stamp, []).append(
                dict(
                    **{k: plan[k] for k in KEYS + ["lot", "token", "due"]}, close=close
                )
            )
    # A five-minute stock reversal can use the other side at the same strike.
    # Save an independent official mark. The journal still checks the exact ID.
    for plan in book["plan"]:
        other = dict(plan, kind="PE" if plan["kind"] == "CE" else "CE")
        bar = lookup.get(contract(other))
        if bar is not None and bar.lot == plan["lot"]:
            marks.setdefault(stamp, []).append(
                dict(
                    **{k: other[k] for k in KEYS + ["lot", "due"]},
                    token=str(int(bar.token)),
                    close=float(bar.close),
                )
            )
    for pair in book["pairs"]:
        swing = pair["Swing"]
        if "net" not in swing:
            bar = quote(pair)
            # Independent comparison only. Never modify the existing swing exit,
            # daily ledger, remaining slots or FYERS levels.
            if (
                pair.get("early_test")
                and swing["held"] == 1
                and swing["mark"] < swing["entry"]
            ):
                fill = down(bar.open * (1 - SLIP))
                result = pnl(swing["entry"], fill, swing["lot"])
                pair["early_exit"] = dict(
                    **result,
                    exit=fill,
                    end=stamp,
                    reason="Weak first close",
                    held=2,
                    entry=swing["entry"],
                    close_friction=0.0,
                )
            settle(swing, bar, day)
    filled = 0
    for p in book["plan"]:
        if p["due"] != stamp:
            raise ValueError("Expired option plan")
        b = quote(p)
        entry, reason = entry_price(p, b.open, b.high)
        if entry is None:
            book["skipped"].append(dict(**p, reason=reason))
            continue
        pair = dict(p, ban=book["ban"], early_test=True)
        for style in STYLES:
            leg = dict(
                entry=entry, lot=p["lot"], held=0, **levels(entry, p["lot"], style)
            )
            settle(leg, b, day, p["trigger"])
            pair[style] = leg
        book["pairs"].append(pair)
        filled += 1
    daily = dict(date=stamp, planned=len(book["plan"]), filled=filled, ban=book["ban"])
    for style in STYLES:
        legs = [pair[style] for pair in book["pairs"]]
        daily[style] = round(sum(x["net"] for x in legs if x.get("end") == stamp), 2)
        daily[style + " open"] = sum("net" not in x for x in legs)
    book["daily"].append(daily)
    book.update(through=stamp, plan=[], due=None, ban=None)


def update_options(previous, day, cash, load, ban, events):
    """Replay pending exits in order. Never invent a plan for a missed day."""
    book = deepcopy(previous if previous and "through" in previous else blank())
    book.pop("error", None)
    if book["through"] == day.isoformat():
        return book
    start = following(date.fromisoformat(book["through"])) if book["through"] else day
    try:
        while start <= day:
            chain = load(start)
            trial = deepcopy(book)
            settle_day(trial, start, chain)
            book = trial
            start = following(start)
    except Exception:
        book["error"] = (
            "Waiting for a complete matching F&O report for "
            + start.isoformat()
            + ". Later option entries are paused."
        )
        return book
    due = following(day)
    try:
        bans = ban(due)
    except Exception:
        bans = None
    busy = {p["symbol"] for p in book["pairs"] if "net" not in p["Swing"]}
    flagged = set(events.get(day, {})) | set(events.get(due, {}))
    busy.update(cash.loc[cash.key.isin(flagged), "symbol"].unique())
    book["ban"] = "Verified" if bans is not None else "Unverified"
    book["due"] = due.isoformat()
    book["eligible"] = int(chain.symbol.nunique())
    book["plan"] = shortlist(cash, chain, day, busy | (bans or set()))
    return book


def comparison(book):
    paired = [pair for pair in book["pairs"] if all("net" in pair[k] for k in STYLES)]
    result = []
    for k in STYLES:
        rows = [p[k] for p in paired]
        net = sum(t["net"] for t in rows)
        result.append(
            {
                "Exit": k,
                "Pairs": len(rows),
                "Net ₹": round(net, 2) if rows else None,
                "Mean ₹": round(net / len(rows), 2) if rows else None,
                "Win %": (
                    round(100 * sum(t["net"] > 0 for t in rows) / len(rows), 1)
                    if rows
                    else None
                ),
                "Worst ₹": min((t["net"] for t in rows), default=None),
                "Ambiguous": sum(bool(t.get("ambiguous")) for t in rows),
            }
        )
    return result


def matched_swings(book):
    """Each output row contains three resolved outcomes from one new fill."""
    rows = []
    for p in book.get("pairs", []):
        if not p.get("early_test") or any("net" not in p[k] for k in STYLES):
            continue
        day = p["Intraday"]
        swing = p["Swing"]
        early = p.get("early_exit", swing)
        rows.append(
            {
                "Entry date": p["due"],
                "Stock": p["symbol"],
                "Expiry": p["expiry"],
                "Strike": p["strike"],
                "Type": p["kind"],
                "Lot": p["lot"],
                "Fill ₹": swing["entry"],
                "Intraday ₹": day["net"],
                "Swing ₹": swing["net"],
                "Early rule ₹": early["net"],
                "Early close used": "early_exit" in p,
                "Swing exit": swing["end"],
                "Early rule exit": early["end"],
                "Swing reason": swing["reason"],
                "Early rule reason": early["reason"],
                "Unclear path": bool(day.get("ambiguous") or swing.get("ambiguous")),
                "Ban list": p.get("ban", "Unverified"),
            }
        )
    return rows
