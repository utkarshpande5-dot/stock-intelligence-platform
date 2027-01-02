"""Read-only comparison of saved ten-session cash accounts on shared NSE dates."""

from datetime import date
from math import isfinite

from services.portfolio import following, session
from services.swing import RULES, SMC


def _path(book, stamp):
    """Reject duplicate, unordered or unusable marks before indexing by date."""
    marks = {}
    last = ""
    for row in book["daily"]:
        day = row["date"]
        parsed = date.fromisoformat(day)
        value = row["nav"]
        if not (
            last < day <= stamp
            and parsed.isoformat() == day
            and session(parsed)
            and type(value) in (float, int)
            and isfinite(value)
            and value > 0
            and isinstance(row["missed"], bool)
        ):
            raise ValueError("Invalid daily mark")
        marks[day] = row
        last = day
    if last != book["through"]:
        raise ValueError("Inconsistent last close")
    if not all(isinstance(book[k], list) for k in ("closed", "skipped")):
        raise ValueError("Incomplete trade history")
    return marks


def _performance(rule, book, marks, days):
    # Older accounts may have open positions and a different high-water mark.
    # Start at the first common close, leaving the saved account untouched.
    start = peak = nav = marks[days[0]]["nav"]
    worst = 0.0
    for day in days[1:]:
        nav = marks[day]["nav"]
        peak = max(peak, nav)
        worst = min(worst, nav / peak - 1)
    return {
        "Rule": rule,
        "Return %": round(100 * (nav / start - 1), 3),
        "Drawdown %": round(100 * worst, 3),
        "Exits": sum(days[0] < t["end"] <= days[-1] for t in book["closed"]),
    }


def compare_cash(doc, span=None):
    """A span of N sessions requires N+1 closes. Never bridge a missing mark."""
    stamp = doc["session"]
    coverage, paths, books = [], {}, {}
    report = dict(coverage=coverage, days=[], results=[], checks=[])
    for rule in (*RULES, SMC):
        group = doc.get("smc" if rule == SMC else "swings") or {}
        book = group.get(rule) or {}
        row = {"Rule": rule, "Through": book.get("through") or "—"}
        coverage.append(row)
        if "error" in group:
            row["Status"] = "Paused"
        elif not book.get("daily"):
            row["Status"] = "Waiting"
        else:
            try:
                marks = _path(book, stamp)
            except (KeyError, TypeError, ValueError):
                row["Status"] = "Invalid history"
                continue
            if stamp not in marks:
                row["Status"] = "Behind"
                continue
            row["Status"] = "Current"
            paths[rule] = marks
            books[rule] = book
    if len(paths) != len(coverage):
        return report

    first = max(next(iter(path)) for path in paths.values())
    days = [first]
    while days[-1] < stamp:
        days.append(following(date.fromisoformat(days[-1])).isoformat())
    if span is not None:
        days = days[-(span + 1):]
    report["days"] = days
    for row in coverage:
        missing = [d for d in days if d not in paths[row["Rule"]]]
        if missing:
            row["Status"] = f"Missing {len(missing)} from {missing[0]}"
    if any(row["Status"] != "Current" for row in coverage):
        return report
    if len(days) <= (span or 1):
        return report

    for rule, marks in paths.items():
        book = books[rule]
        report["results"].append(_performance(rule, book, marks, days))
        # A decision at the last close can only affect a later session.
        missed = sum(marks[d]["missed"] for d in days[:-1])
        skipped = [p for p in book["skipped"] if days[0] < p["due"] <= stamp]
        report["checks"].append(
            {
                "Rule": rule,
                "Missed reviews": missed,
                "Skipped": len(skipped),
                "Missing open": sum(p["reason"] == "No opening print" for p in skipped),
            }
        )
    return report
