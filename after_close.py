"""Single action entry point. Write only the encrypted, validated daily snapshot."""

from datetime import datetime, date, time
from pathlib import Path
from zoneinfo import ZoneInfo
import os
from services import saved_scan
from services.feed import Feed, CUTOFF, retry
from services.portfolio import session, following, update
from services.ranking import assemble, day_quotes


def archive(doc):
    if "archive" in doc:
        return doc["archive"]
    return dict(
        previous_session=doc.get("session"),
        journal=doc.get("leaders", {}).get("journal", {}),
        forward=doc.get("forward", []),
        regime=doc.get("regime", {}).get("log", []),
        rules=doc.get("strategies", {}).get("history", []),
    )


def build(previous, d, feed):
    previous = previous or {}
    if previous.get("session", "") > d.isoformat():
        return None
    paper = previous.get("paper_version")
    if paper and paper != 4:
        raise ValueError("Unexpected state version")
    if paper and previous["session"] == d.isoformat():
        return None
    prior = previous["books"] if paper else None
    if paper:
        for b in prior.values():
            if b["daily"][-1]["date"] != previous["session"]:
                raise ValueError("State mismatch")
    days = []
    day = following(date.fromisoformat(previous["session"])) if paper else d
    while day <= d:
        days.append(day)
        day = following(day)
    history, seed, events, index = feed.collect(d)
    quotes = day_quotes(history, days)
    structure = {}
    ranked, panel = assemble(history, seed, events, structure=structure)
    # A missing rank universe must never be mistaken for a decision to liquidate.
    if not ranked:
        raise ValueError("No eligible universe")
    books = update(prior, days, d, quotes, events, index, ranked)
    tri = dict(previous.get("tri", {}))
    ledger = books["weekly"]["daily"]
    missing = [row["date"] for row in ledger if row["date"] not in tri]
    if missing:
        try:
            start = date.fromisoformat(min(missing))
            values = retry(lambda: feed.series(start, d, True))
            for day, value in values.items():
                if day.isoformat() in missing:
                    tri[day.isoformat()] = value
        except Exception:
            pass
    # An unavailable option report must never hold up the cash accounts.
    options = dict(previous.get("options") or {})
    try:
        from services.options_data import daily_book

        options = daily_book(
            feed, options, d, history[history.date.eq(d.isoformat())], events
        )
    except Exception:
        options["error"] = "Option accounting paused. Previous results retained."
    try:
        from services.swing import update_cash

        swings = update_cash(previous.get("swings"), d, history, events, index, ranked)
    except Exception:
        swings = dict(previous.get("swings") or {})
        swings["error"] = (
            "The cash swing comparison is paused. Check session prices and share events. "
            "Earlier records have been retained."
        )
    try:
        from services.swing import update_trial

        trial = update_trial(
            previous.get("swing_trial"), d, history, events, index, ranked
        )
    except Exception:
        trial = dict(previous.get("swing_trial") or {})
        trial["error"] = (
            "Matched cash study paused. Previous balances retained. Check prices and corporate actions."
        )
    try:
        from services.swing import update_cash

        smc = update_cash(
            previous.get("smc"), d, history, events, index, ranked, structure=structure
        )
    except Exception:
        smc = dict(previous.get("smc") or {})
        smc["error"] = (
            "SMC test paused. Check prices and share events. Earlier balances were retained."
        )
    history = list(previous.get("lab_history", []))
    try:
        from services.lab import research

        lab = research(**panel)
        if "error" not in lab:
            history.append(
                dict(
                    date=d.isoformat(),
                    rule=" and ".join(lab["conditions"]),
                    trades=lab["test"]["trades"],
                    mean=lab["test"]["mean"],
                    baseline=lab["all"]["mean"],
                )
            )
    except Exception:
        lab = dict(
            error="Research model unavailable. Portfolio accounting completed independently."
        )
    return dict(
        format=1,
        rows=[],
        paper_version=4,
        session=d.isoformat(),
        books=books,
        options=options,
        swings=swings,
        smc=smc,
        swing_trial=trial,
        tri=tri,
        lab=lab,
        lab_history=history[-60:],
        index=list(index),
        rank_count=len(ranked),
        quotes=len(quotes[d]),
        archive=archive(previous),
        scope_id="NSE-v4",
        screenable=len(ranked),
    )


def component_warnings(report, day):
    """Return only fixed diagnostic labels. A valid empty plan is healthy."""
    from services.portfolio import BOOKS
    from services.swing import RULES, SMC

    stamp = day.isoformat()

    def current(account):
        daily = account.get("daily")
        return bool(daily) and daily[-1].get("date") == stamp

    def updated(group, rules):
        return "error" not in group and all(
            group.get(rule, {}).get("through") == stamp and current(group[rule])
            for rule in rules
        )

    issues = []
    books = report.get("books", {})
    if report.get("session") != stamp or not all(
        current(books.get(name, {})) for name in BOOKS
    ):
        issues.append("cash portfolios")
    options = report.get("options", {})
    if (
        "error" in options
        or options.get("through") != stamp
        or not current(options)
        or options.get("due") != following(day).isoformat()
    ):
        issues.append("stock options")
    if not updated(report.get("swings", {}), RULES):
        issues.append("cash swings")
    trial = report.get("swing_trial", {})
    if "error" in trial or not all(
        updated(trial.get(limit, {}), RULES) for limit in ("10 sessions", "30 sessions")
    ):
        issues.append("swing comparison")
    if not updated(report.get("smc", {}), (SMC,)):
        issues.append("Smart Money cash")
    lab = report.get("lab", {})
    if "error" in lab or lab.get("test_end") != stamp:
        issues.append("AI research")
    return issues


def log_health(report, day):
    # The public log must never interpolate provider messages or report values.
    # Diagnostics are independent of the transaction that saved the accounts.
    try:
        issues = component_warnings(report, day)
    except Exception:
        print("::warning::Screener health check unavailable")
        return
    if issues:
        print("::warning::Screener components incomplete - " + ", ".join(issues))
    else:
        print("Screener components current.")


def run(now, password, path=saved_scan.FILE, feed=None):
    d = now.date()
    if d <= CUTOFF or d.year > 2027:
        raise ValueError("Refresh the NSE calendar")
    if not session(d) or now.time() < time(16):
        return False
    prior = saved_scan.unpack(path.read_bytes(), password) if path.exists() else None
    if feed is None:
        folder = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "nse-v4-public"
        feed = Feed(folder)
    report = build(prior, d, feed)
    if not report:
        return False
    final = datetime.now(ZoneInfo("Asia/Kolkata"))
    if os.getenv("GITHUB_ACTIONS") == "true" and final.date() != d:
        raise ValueError("Late decision")
    report["saved"] = final.strftime("%d %b %Y · %H:%M IST")
    published = saved_scan.publish(report, password, path)
    if published:
        log_health(report, d)
    return published


if __name__ == "__main__":
    try:
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        if os.getenv("MANUAL_SCOPE") in ("starter", "watchlist"):
            print("Small-universe previews are retired. Existing state preserved.")
        else:
            # A delayed public file previously left the following day without a list.
            # Retry transient transport failures only. Never relax data validation.
            from requests import RequestException
            from time import sleep

            for attempt in range(3):
                try:
                    result = run(now, os.environ["SCAN_PASSWORD"])
                    break
                except RequestException:
                    if attempt == 2:
                        raise
                    print("Public market data request failed. Retrying.", flush=True)
                    sleep(90 * (attempt + 1))
            print(
                "Encrypted paper portfolios updated."
                if result
                else "No new completed session."
            )
    except Exception as exc:
        print(
            f"Daily update stopped ({type(exc).__name__}). Previous accounts preserved. Check publication times, data and report password."
        )
        raise SystemExit(1)
