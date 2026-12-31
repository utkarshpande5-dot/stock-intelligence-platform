"""One-lot paper alternatives driven only by newly observed FYERS trades."""

from datetime import date, datetime, time
from math import isfinite
import json
import zlib
from secrets import token_hex

from services import options as o, option_quotes as oq, saved_scan
from services.portfolio import following


def identity(p):
    return (*o.contract(p), p["token"], p["lot"], p["due"])


def dates(p):
    first = date.fromisoformat(p["due"])
    second = following(first)
    return [first.isoformat(), second.isoformat(), following(second).isoformat()]


def fresh(q, now):
    v = oq.trade_values(q)
    if (
        v
        and oq.active(now)
        and oq.active(v[0])
        and 0 <= (now - v[0]).total_seconds() <= 30
    ):
        return v
    return None


def outstanding(p):
    return "Swing" in p and "net" not in p["Swing"]


def watch(journal, book, today):
    if book.get("error") or book.get("due") != today:
        return []
    carry = [p for p in journal if outstanding(p) and p["due"] < today <= dates(p)[-1]]
    busy = {p["symbol"] for p in carry}
    return carry + [
        p for p in book["plan"] if p["due"] == today and p["symbol"] not in busy
    ]


def lookup(journal, plan):
    return next((p for p in reversed(journal) if identity(p) == identity(plan)), None)


def observe(journal, book, plan, q, now):
    """Record one poll only. Never use cumulative high/low for a fill."""
    today = now.date().isoformat()
    values = fresh(q, now)
    if not values or not any(
        identity(plan) == identity(p) for p in watch(journal, book, today)
    ):
        return False
    stamp, ltp, opening, _, _ = values
    row = lookup(journal, plan)
    if not row:
        row = dict(plan, ban=book.get("ban"), seen={}, partial=False)
        journal.append(row)
    if row.get("skip") or ("Swing" in row and not outstanding(row)):
        return False
    if row.get("last", "") >= stamp.isoformat():
        return False
    start = datetime.combine(now.date(), time(9, 15), now.tzinfo)
    prior = (
        datetime.fromisoformat(row["seen"][today]) if today in row["seen"] else start
    )
    if (now - prior).total_seconds() > 90:
        row["partial"] = True
    row["seen"][today] = now.isoformat()
    row.update(last=stamp.isoformat(), ltp=ltp)
    if "Swing" not in row:
        if opening > plan["maximum"]:
            row["skip"] = "Opening gap"
        elif ltp > plan["maximum"]:
            row["skip"] = "First observed trigger above cap"
        elif ltp >= plan["trigger"]:
            entry = o.up(ltp * (1 + o.SLIP))
            if (entry * plan["lot"] * (1 + o.BUY) + o.FLAT) > o.LIMIT:
                row["skip"] = "Premium limit"
                return True
            row.update(
                entered=now.isoformat(), trade_time=stamp.isoformat(), premium=ltp
            )
            for style in o.STYLES:
                row[style] = dict(
                    entry=entry, lot=plan["lot"], **o.levels(entry, plan["lot"], style)
                )
        return True
    # Never exit on the entry sample or a delayed pre-entry print.
    if stamp <= datetime.fromisoformat(row["entered"]):
        return True
    for style in o.STYLES:
        leg = row[style]
        if "net" in leg or (style == "Intraday" and today != row["due"]):
            continue
        if ltp <= leg["stop"] or ltp >= leg["target"]:
            leg.update(
                observed=now.isoformat(), trade_time=stamp.isoformat(), premium=ltp
            )
            o.finish(
                leg,
                min(leg["target"], ltp),
                now.date(),
                "Stop" if ltp <= leg["stop"] else "Target",
            )
    return True


def reconcile(journal, book):
    """Only a matching exchange close can settle a timed exit."""
    through = book.get("through") or ""
    for row in journal:
        if row["due"] > through:
            continue
        sessions = dates(row)
        for day in sessions:
            if day > through or day > row.get("Swing", {}).get("end", sessions[-1]):
                break
            if day > row["due"] and "Swing" not in row:
                break
            if (
                not row.get("skip")
                and row.get("Swing", {}).get("observed", "")[:10] != day
            ):
                last = row["seen"].get(day)
                if not last or datetime.fromisoformat(last).time() < time(15, 28, 30):
                    row["partial"] = True
            if "Swing" not in row:
                row.setdefault("skip", "No observed entry")
                break
            for style in o.STYLES:
                leg = row[style]
                if "net" in leg or day != sessions[leg["sessions"] - 1]:
                    continue
                marks = [
                    m["close"]
                    for m in book.get("closing_marks", {}).get(day, [])
                    if identity(m) == identity(row)
                ]
                if len(marks) == 1 and isfinite(marks[0]) and marks[0] > 0:
                    o.finish(leg, marks[0], date.fromisoformat(day), "Official close")


def summary(journal):
    pairs = [p for p in journal if "Swing" in p]
    complete = [p for p in pairs if all("net" in p[k] for k in o.STYLES)]
    return o.comparison(dict(pairs=pairs)), o.comparison(
        dict(pairs=[p for p in complete if not p["partial"]])
    )


class Vault:
    """A separate encrypted browser journal. The key lives only in the unlocked tab."""

    def __init__(self, password):
        self.box = saved_scan.cipher(password, b"SIT-FYERS-paper-v1")
        self.rows = None
        self.five = []
        self.version = ""
        self.previous = ""
        self.blob = ""
        self.failure = False
        self.dirty = False

    def restore(self, blob):
        if self.rows or self.five:
            raise ValueError("Existing ledger")
        if not blob:
            self.rows = []
            return
        if len(blob) > 4_000_000:
            raise ValueError("Oversized file")
        revision, encoded = blob.split(".", 1)
        payload = json.loads(zlib.decompress(self.box.decrypt(encoded.encode("ascii"))))
        if payload["version"] != revision or not isinstance(payload["rows"], list):
            raise ValueError("Unexpected ledger")
        if not isinstance(payload.get("five", []), list):
            raise ValueError("Unexpected SMC ledger")
        self.five = payload.get("five", [])
        self.rows = payload["rows"]
        self.version = revision
        self.blob = blob

    def save(self):
        self.dirty = False
        self.previous = self.version
        self.version = token_hex(16)
        raw = json.dumps(
            dict(version=self.version, rows=self.rows, five=self.five),
            allow_nan=False,
            separators=(",", ":"),
        )
        self.blob = (
            self.version
            + "."
            + self.box.encrypt(zlib.compress(raw.encode())).decode("ascii")
        )
