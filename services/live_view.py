"""UI for the private FYERS journal. Only ciphertext enters browser storage."""

from datetime import datetime
from copy import deepcopy

import pandas as pd
import streamlit as st
from services import live_paper as lp, smc_options as so
from services.options import STYLES

storage = st.components.v2.component(
    "private_paper_journal",
    js="""
    export default function ({data, setStateValue, parentElement}) {
        const key = "sit.paper.fyers.v1";
        try {
            const raw = window.localStorage.getItem(key) || "";
            if (data.read) {
                setStateValue("initial", raw || "empty");
                return;
            }
            const prior = raw.split(".", 1)[0];
            if (raw !== data.blob) {
                if (prior !== data.previous) {
                    setStateValue("problem", "conflict");
                    return;
                }
                window.localStorage.setItem(key, data.blob);
            }
            parentElement.textContent = "Encrypted journal saved in this browser";
        } catch (error) {
            setStateValue("problem", "blocked");
        }
    }
    """,
)


def vault():
    return st.session_state.get("paper_vault")


def start(book):
    v = vault()
    if v is None:
        st.warning("Lock and reopen the report to initialise live paper trading.")
        return
    if v.rows is None:
        reply = storage(
            key="journal_read",
            data={"read": True},
            default={"initial": None, "problem": None},
            on_initial_change=lambda: None,
            on_problem_change=lambda: None,
        )
        if reply.problem:
            v.failure = True
        elif reply.initial:
            try:
                v.restore("" if reply.initial == "empty" else reply.initial)
            except Exception:
                v.failure = True
        if not v.failure and v.rows is None:
            st.caption("Opening this browser’s encrypted paper journal…")
            return
    if v.failure:
        st.error(
            "Live recording paused. Use one tab, allow site storage and reload with the original report password. Keep any backup."
        )
        return
    before = deepcopy(v.rows)
    lp.reconcile(v.rows, book)
    if before != v.rows:
        v.dirty = True


def ready():
    v = vault()
    return v is not None and v.rows is not None and not v.failure


def snapshot():
    v = vault()
    if v and v.dirty and not v.failure:
        v.save()
    if v and v.blob and not v.failure:
        result = storage(
            key="journal_write",
            data=dict(read=False, previous=v.previous, blob=v.blob),
            default={"problem": None},
            on_problem_change=lambda: None,
        )
        if result.problem:
            v.failure = True
            st.error(
                "Browser save failed or another tab changed the journal. Save a backup, close other tabs and reload."
            )


def events(rows):
    for p in reversed(rows):
        for k in STYLES if "Swing" in p else ["—"]:
            leg = p.get(k, {})
            yield {
                "Day": p["due"],
                "Stock": p["symbol"],
                "Strike": p["strike"],
                "Type": p["kind"],
                "Style": k,
                "Net ₹": leg.get("net"),
                "Status": p.get("skip")
                or leg.get("reason")
                or ("Open" if leg else "Watching"),
                "Entry ₹": leg.get("entry"),
                "SL ₹": leg.get("stop"),
                "Target ₹": leg.get("target"),
                "Exit ₹": leg.get("exit"),
                "Exit date": leg.get("end"),
                "Expiry": p["expiry"],
                "Lot": p["lot"],
                "Entry observed IST": p.get("entered"),
                "Entry trade IST": p.get("trade_time"),
                "Exit observed IST": leg.get("observed"),
                "Exit trade IST": leg.get("trade_time"),
                "Fees ₹": leg.get("costs"),
                "Close slippage ₹": leg.get("close_friction"),
                "Ban check": p.get("ban"),
                "Gap flagged": p["partial"],
                "Last print IST": p["last"],
            }


def journal(book, now):
    v = vault()
    if v is None or v.rows is None:
        return
    before = deepcopy(v.five)
    so.reconcile(v.five, book, now)
    if before != v.five:
        v.dirty = True
    snapshot()
    five_results(v.five, now)
    st.subheader("Original watchlist · Live paper results")
    st.caption(
        "Saved on this browser and device. Keep a backup before clearing site data or changing devices. No broker orders."
    )
    if not v.rows and not v.five:
        st.info(
            "No fresh watchlist trades recorded here yet. Manual quote tests never create entries."
        )
        with st.expander("Restore a live journal"):
            upload = st.file_uploader(
                "Encrypted journal from this app", type=["sit"], key="live_upload"
            )
            if upload and st.button("Restore backup"):
                try:
                    if upload.size > 4_000_000:
                        raise ValueError()
                    v.restore(upload.getvalue().decode("ascii"))
                except Exception:
                    st.error("Backup could not be verified with this report password.")
                else:
                    v.dirty = True
                    v.version = ""
                    st.rerun()
        return
    pairs = [p for p in v.rows if "Swing" in p]
    all_results, continuous = lp.summary(v.rows)
    matched = all_results[0]["Pairs"]
    st.write(
        f"**Entries {len(pairs)}** · Completed pairs {matched} · Pending {len(pairs)-matched}"
    )
    unverified = sum(p.get("ban") != "Verified" for p in pairs)
    if unverified:
        st.caption(
            f"Entries with an unverified ban list · {unverified}. These may include restricted contracts."
        )
    pending = []
    for p in pairs:
        for k in STYLES:
            leg = p[k]
            if "net" not in leg:
                last = lp.dates(p)[leg["sessions"] - 1]
                if last < now.date().isoformat() or (
                    last == now.date().isoformat() and now.hour * 60 + now.minute >= 930
                ):
                    pending.append(f"{p['symbol']} {k} · {last}")
    if pending:
        st.warning("Waiting for matching official closes · " + " / ".join(pending))
    if matched:
        cols = ["Exit", "Pairs", "Net ₹", "Mean ₹", "Win %", "Worst ₹"]
        st.dataframe(pd.DataFrame(all_results)[cols], width="stretch", hide_index=True)
        st.caption(
            "After estimated costs on the same completed entries. Compare the two exits separately."
        )
    gaps = sum(p["partial"] for p in v.rows)
    if gaps:
        st.warning(
            f"Gap flags · {gaps}. A late start, early stop or over 90 seconds between fresh observations can change the result."
        )
        if matched:
            with st.expander("Exclude flagged entries"):
                if continuous[0]["Pairs"]:
                    st.dataframe(
                        pd.DataFrame(continuous)[cols], width="stretch", hide_index=True
                    )
                else:
                    st.caption("No completed pairs without a gap flag.")
    frame = pd.DataFrame(events(v.rows))
    if not frame.empty:
        regular_history(frame)
    else:
        st.caption("No observations in the original strategy yet.")
    backup(v)


def regular_history(frame):
    with st.expander("Daily net P&L and observed trades"):
        done = frame.dropna(subset=["Net ₹"])
        if len(done):
            daily = done.pivot_table(
                index="Exit date", columns="Style", values="Net ₹", aggfunc="sum"
            ).sort_index(ascending=False)
            st.dataframe(daily, width="stretch")
            st.caption("Realised rupees by exit date. Open legs are excluded.")
        st.dataframe(frame, width="stretch", hide_index=True)
        st.download_button(
            "Export live trades CSV",
            frame.to_csv(index=False).encode("utf-8-sig"),
            "observed-trades.csv",
            "text/csv",
            on_click="ignore",
        )


def backup(v):
    st.download_button(
        "Save encrypted backup",
        v.blob.encode("ascii"),
        "fyers-paper.sit",
        "application/octet-stream",
        on_click="ignore",
    )
    st.caption(
        "Use the same report password to restore on an empty browser. Open one scanner tab only."
    )


def card(p, quote, now, matched):
    row = lp.lookup(vault().rows, p)
    value = lp.fresh(quote, now)
    if not matched:
        st.warning("No exact FYERS match. Recording paused for this contract.")
    elif value:
        st.write(f"₹{value[1]:,.2f} · Last trade {value[0]:%H:%M:%S} IST")
    else:
        st.caption("Waiting for a verified trade less than 30 seconds old.")
    if not row or "Swing" not in row:
        if row and row.get("skip"):
            st.write("Skipped · " + row["skip"])
        else:
            st.write(
                f"Watching · Trigger ₹{p['trigger']:.2f} · Cap ₹{p['maximum']:.2f}"
            )
        return
    st.write(
        f"**Triggered · Paper entry ₹{row['Swing']['entry']:.2f}** · {row['lot']} units · {datetime.fromisoformat(row['entered']):%d %b %H:%M:%S} IST"
    )
    for k in STYLES:
        leg = row[k]
        if "net" in leg:
            st.write(
                f"{k} · {leg['reason']} ₹{leg['exit']:.2f} · Net ₹{leg['net']:+,.2f}"
            )
        elif k == "Intraday" and p["due"] < now.date().isoformat():
            st.write("Intraday · Awaiting official close")
        else:
            st.write(f"{k} · SL ₹{leg['stop']:.2f} · Target ₹{leg['target']:.2f}")


def five_levels(rotation, book):
    st.markdown("**Smart Money · 5-minute stock levels**")
    rows = []
    for p in book["plan"]:
        state = rotation.charts.get(p["symbol"], {})
        label = {1: "Strong Low", -1: "Strong High"}.get(state.get("bias"), "—")
        rows.append(
            {
                "Stock": p["symbol"],
                "Closed IST": state["end"].strftime("%H:%M") if state else "—",
                "Structure": label,
                "Level ₹": state.get("current_level"),
                "Check": state.get("state", "Awaiting 5-minute close"),
            }
        )
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "Last completed stock candles in IST. A level can move after a rejection. The journal preserves the level tested."
        )
    else:
        st.caption("No new underlying stocks on this watchlist.")


def five_results(rows, now):
    st.subheader("Smart Money · 5-minute F&O")
    st.write("**Strong Low → long call** · **Strong High → long put**")
    with st.expander("How the five-minute test works"):
        st.write(
            "The stock must touch or sweep a prior strong level and close back inside. "
            "An internal change of character (CHoCH) must confirm on that candle or the next two, "
            "in the same session, with the swing direction intact. Weak or unknown levels are ignored."
        )
        st.caption(
            "Strong Low is the running low in a bullish swing. Strong High is the running high in a bearish swing. A stock must close back above the low or below the high. This test never writes options."
        )
        st.write(
            "The scanner checks completed five-minute bars on today’s watchlist stocks. "
            "It uses the saved strike and expiry, choosing CE or PE from the reversal. "
            "The first fresh premium after detection must arrive within 90 seconds of the candle close. "
            "At most one simulated lot per stock per day, ₹2 minimum premium and ₹40,000 maximum cost."
        )
        st.write(
            "20% premium stop · 2R target after costs · Official close if still open. "
            "Allow 0.5% slippage per side and estimated fees. Timing gaps may miss stops and targets."
        )
        st.caption(
            "Adapted from [Smart Money Concepts © LuxAlgo](https://www.luxalgo.com/library/indicator/smart-money-concepts-smc/) "
            "under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). "
            "Python calculation with 252 closed bars and 5/50 structure lengths. Chart history can differ."
        )
    if not rows:
        st.caption(
            "No confirmed reversals saved in this browser yet. Checks run alongside the original FYERS monitor."
        )
        return
    trades = []
    for row in reversed(rows):
        leg = row.get("leg", {})
        status = leg.get("reason") or row.get("skip")
        if not status:
            status = "Awaiting print"
            if leg:
                status = (
                    "Open"
                    if now.date().isoformat() == row["due"]
                    and now.hour * 60 + now.minute < 930
                    else "Awaiting official close"
                )
        trades.append(
            {
                "Date": row["due"],
                "IST": row["signal"][11:16],
                "Stock": row["symbol"],
                "Side": row["kind"],
                "Strike": row["strike"],
                "Status": status,
                "Net ₹": leg.get("net"),
                "Tested": "Strong Low" if row["kind"] == "CE" else "Strong High",
                "Level ₹": row["level"],
                "CHoCH ₹": row["broken"],
                "Stock close ₹": row["stock"],
                "Entry ₹": leg.get("entry"),
                "Stop ₹": leg.get("stop"),
                "Target ₹": leg.get("target"),
                "Exit ₹": leg.get("exit"),
                "Costs ₹": leg.get("costs"),
                "Close friction ₹": leg.get("close_friction"),
                "Expiry": row["expiry"],
                "Lot": row["lot"],
                "Touch bar IST": row["touch"],
                "Internal pivot IST": row.get("pivot"),
                "Prior break IST": row.get("previous"),
                "Detected IST": row["detected"],
                "Entry print IST": row.get("entry_print"),
                "Exit observed IST": leg.get("observed"),
                "Exit print IST": leg.get("trade_time"),
                "Ban check": row.get("ban"),
                "Gap flag": row["partial"],
            }
        )
    closed = [t for t in trades if t["Net ₹"] is not None]
    if closed:
        net = sum(t["Net ₹"] for t in closed)
        rate = sum(t["Net ₹"] > 0 for t in closed) / len(closed)
        st.write(f"**Net ₹{net:+,.2f}** · {len(closed)} closed · {rate:.1%} profitable")
    if any(t["Gap flag"] or t["Ban check"] != "Verified" for t in trades):
        st.warning(
            "Some records have observation gaps or unverified ban checks. See the export for details."
        )
    for t in trades:
        if t["Status"] in ("Open", "Awaiting print", "Awaiting official close"):
            with st.container(border=True):
                st.write(
                    f"**{t['Stock']} · ₹{t['Strike']:g} {t['Side']}** · {t['Expiry']} expiry · {t['Status']}"
                )
                st.write(
                    f"{t['Tested']} ₹{t['Level ₹']:,.2f} · CHoCH at {t['IST']} IST"
                )
                if t["Entry ₹"] is not None:
                    st.write(
                        f"Entry ₹{t['Entry ₹']:.2f} · Stop ₹{t['Stop ₹']:.2f} · Target ₹{t['Target ₹']:.2f}"
                    )
    with st.expander("Five-minute paper trades and daily P&L"):
        if closed:
            st.dataframe(
                pd.DataFrame(closed)
                .pivot_table(
                    index="Date", columns="Side", values="Net ₹", aggfunc="sum"
                )
                .sort_index(ascending=False),
                width="stretch",
            )
        frame = pd.DataFrame(trades)
        st.dataframe(frame, hide_index=True, width="stretch")
        st.download_button(
            "Export five-minute CSV",
            frame.to_csv(index=False).encode("utf-8-sig"),
            "smc-five-minute.csv",
            "text/csv",
            on_click="ignore",
        )
