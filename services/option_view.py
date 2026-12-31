"""Personal NSE stock-option workspace. Requires the existing report unlock."""

from datetime import datetime, date
from zoneinfo import ZoneInfo
from hashlib import sha256
from services import saved_scan, option_quotes as oq

import pandas as pd
import streamlit as st

from services.options import STYLES, SLIP, up, levels, comparison
from services.portfolio import following

IST = ZoneInfo("Asia/Kolkata")


def name(p):
    exp = date.fromisoformat(p["expiry"])
    return f"{p['symbol']} · {exp:%d %b %Y} · {p['strike']:g} {p['kind']}"


def figures(p, entry):
    rows = []
    for style in STYLES:
        l = levels(entry, p["lot"], style)
        rows.append(
            {
                "Exit": style,
                "SL ₹": l["stop"],
                "Target ₹": l["target"],
                "Lot risk ₹": l["risk"],
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def plans(book):
    due = date.fromisoformat(book["due"])
    now = datetime.now(IST)
    st.subheader(f"Watchlist · {due:%d %b %Y}")
    st.caption(
        f"{book['eligible']:,} stocks with traded contracts on {book['through']} · {len(book['plan'])} setups"
    )
    if due < now.date() or (now.date() == due and now.hour * 60 + now.minute >= 930):
        st.info("This entry window has ended. Wait for the next closing report.")
    if not book["plan"]:
        st.write("No new contracts passed the rules.")
        return
    if book["ban"] != "Verified":
        st.warning(
            "The F&O ban list for this date was unavailable. Simulations may include restricted contracts. Check the exchange list separately."
        )
    st.caption(
        "All levels are option premiums per share. Both scenarios use the same simulated entry."
    )
    for p in book["plan"]:
        with st.container(border=True):
            bias = "Bullish call" if p["kind"] == "CE" else "Bearish put"
            st.markdown(f"**{bias} · {name(p)}**")
            st.caption(
                f"Stock open to close {p['move']:+.2f}% · {p['volume']:,} contracts traded · Lot of {p['lot']:,}"
            )
            st.markdown(
                f"**Trigger ₹{p['trigger']:,.2f}** · Skip if the option opens above ₹{p['maximum']:,.2f}"
            )
            entry = up(p["trigger"] * (1 + SLIP))
            st.write(
                f"Model entry ₹{entry:,.2f} at trigger · Premium for one lot ₹{entry*p['lot']:,.2f}"
            )
            figures(p, entry)
            st.caption(
                f"Time exits at the official close on {due:%d %b} and {following(following(due)):%d %b} respectively."
            )
            with st.expander("Adjust for a higher option open"):
                opening = st.number_input(
                    "Opening premium (₹)",
                    min_value=0.0,
                    value=float(p["trigger"]),
                    step=0.05,
                    key="opening_" + str(due) + p["token"],
                )
                if opening > p["maximum"]:
                    st.info("Skip this contract. The opening gap exceeds the limit.")
                else:
                    entry = up(max(opening, p["trigger"]) * (1 + SLIP))
                    st.write(f"Simulated fill if triggered ₹{entry:,.2f}")
                    figures(p, entry)


def ledger(book):
    st.subheader("Intraday vs swing")
    rows = comparison(book)
    matched = rows[0]["Pairs"]
    pending = len(book["pairs"]) - matched
    unchecked = sum(p.get("ban") != "Verified" for p in book["pairs"])
    if unchecked:
        st.warning(
            f"The ban list was unavailable for {unchecked} paper entries. "
            "These are included in the ledger and may have been restricted."
        )
    if not matched:
        st.info(
            "Profit comparison starts after both exits have closed on the same entry."
        )
    else:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        delta = rows[1]["Net ₹"] - rows[0]["Net ₹"]
        st.write(
            f"Swing minus intraday ₹{delta:+,.2f} across {matched} completed pairs."
        )
    st.caption(
        f"{pending} pairs awaiting a swing exit · {len(book['skipped'])} skipped setups. Net P&L includes estimated costs. The two outcomes are alternatives."
    )
    for p in book["pairs"]:
        leg = p["Swing"]
        if "net" not in leg:
            with st.container(border=True):
                st.markdown(f"**Open swing · {name(p)}**")
                st.write(
                    f"Session {leg['held']} of 3 · Entry ₹{leg['entry']:.2f} · Last close ₹{leg['mark']:.2f}"
                )
                st.write(f"Stop ₹{leg['stop']:.2f} · Target ₹{leg['target']:.2f}")
    with st.expander("Daily realised P&L and paper fills"):
        st.caption(
            "Rupees by exit date. The two daily totals can cover different entries. Open trades are excluded."
        )
        st.dataframe(
            pd.DataFrame(book["daily"][::-1]), hide_index=True, width="stretch"
        )
        fills = []
        for p in reversed(book["pairs"]):
            for k in STYLES:
                t = p[k]
                fills.append(
                    {
                        "Day": p["due"],
                        "Contract": name(p),
                        "Style": k,
                        "Net ₹": t.get("net"),
                        "Outcome": t.get("reason", "Open"),
                        "Exit day": t.get("end"),
                        "Lot": p["lot"],
                        "Entry ₹": t["entry"],
                        "SL ₹": t["stop"],
                        "Target ₹": t["target"],
                        "Exit ₹": t.get("exit"),
                        "Gross ₹": t.get("gross"),
                        "Fees ₹": t.get("costs"),
                        "Close slippage ₹": t.get("close_friction"),
                        "Ambiguous": bool(t.get("ambiguous")),
                        "Ban check": p.get("ban", "Unverified"),
                    }
                )
        if fills:
            df = pd.DataFrame(fills)
            st.dataframe(df, hide_index=True, width="stretch")
            st.download_button(
                "Download fills",
                df.to_csv(index=False),
                "paper-options.csv",
                "text/csv",
            )
        if book["skipped"]:
            st.dataframe(
                pd.DataFrame(
                    [
                        {"Day": p["due"], "Contract": name(p), "Reason": p["reason"]}
                        for p in reversed(book["skipped"])
                    ]
                ),
                hide_index=True,
                width="stretch",
            )


@st.cache_resource(ttl=3600, max_entries=2, show_spinner=False)
def instruments(provider, day):
    return oq.download(provider)


def settings():
    try:
        provider = st.secrets.get("OPTION_PROVIDER", "")
        prefix = "KITE" if provider == "Zerodha" else "DHAN"
        key = "KITE_API_KEY" if prefix == "KITE" else "DHAN_CLIENT_ID"
        return provider, (
            str(st.secrets.get(key, "")).strip(),
            str(st.secrets.get(prefix + "_ACCESS_TOKEN", "")).strip(),
        )
    except Exception:
        return "", ("", "")


@st.fragment(run_every=10)
def monitor(book):
    # Do not poll after relock, a report replacement or a change of session.
    unlocked = st.session_state.get("unlocked_scan")
    if not unlocked or unlocked[1].get("options") != book:
        return
    if sha256(saved_scan.FILE.read_bytes()).hexdigest() != unlocked[0]:
        st.rerun()
    provider, keys = settings()
    now = datetime.now(IST)
    if not oq.active(now) or book["due"] != now.date().isoformat():
        st.info("Outside this watchlist’s regular trading session. Live checks paused.")
        return
    if provider not in oq.DIRECTORIES or not all(keys):
        st.warning("Broker settings are unavailable.")
        return
    carry = [p for p in book["pairs"] if "net" not in p["Swing"]]
    rows = book["plan"] + carry
    if not rows:
        st.caption("No contracts to monitor.")
        return
    try:
        master = instruments(provider, now.date())
        selected = {p["token"]: v for p in rows if (v := oq.match(master, p))}
        quotes = oq.snapshots(provider, keys, selected)
    except PermissionError:
        st.warning(
            "Broker session rejected. Check the daily access token and market data subscription in your broker account."
        )
        return
    except Exception:
        st.warning(
            "Quotes unavailable. Check session access and data permissions. No live signals shown."
        )
        return
    now = datetime.now(IST)
    st.caption(
        f"{provider} · Checked at {now:%H:%M:%S} IST · Every 10 seconds while this page is open. A touch may have occurred earlier."
    )
    if book["ban"] != "Verified":
        st.warning(
            "The trading ban list is unverified. These levels are for simulation only."
        )
    for p in rows:
        result = oq.assess(p, quotes.get(p["token"]), now, "Swing" in p)
        with st.container(border=True):
            st.markdown(f"**{name(p)}**")
            if not result:
                st.caption("No verified trade within 30 seconds. Signal withheld.")
                continue
            st.write(
                f"₹{result['ltp']:.2f} · {result['stamp']} IST · {result['state']}"
            )
            if "Swing" not in p:
                st.write(f"Trigger ₹{p['trigger']:.2f} · Max open ₹{p['maximum']:.2f}")
            if "entry" in result:
                st.write(f"Model entry ₹{result['entry']:.2f} including slippage")
            for k, status, stop, target in result["statuses"]:
                st.write(f"{k} · {status} · SL ₹{stop:.2f} · Target ₹{target:.2f}")


def live(book):
    provider, keys = settings()
    if provider not in oq.DIRECTORIES or not all(keys):
        st.info(
            "Live quotes off. The daily paper test runs without a broker connection."
        )
    else:
        st.caption(f"{provider} configured · Session status depends on current quotes")
        if book.get("due") and not book.get("error"):
            monitor(book)
    with st.expander("Phone alerts and optional broker setup"):
        st.write(
            "For a free Kite notification, open the exact option and tap Set alert. Choose a simple alert with last traded price at or above the trigger. Check the opening gap separately. Avoid order triggers."
        )
        st.write(
            "Dhan also offers price alerts. Check that the specific option supports them. Remove unused alerts after the session."
        )
        st.write(
            "The optional live panel uses your own market data subscription and only checks contracts on today’s list and open swings. It cannot place orders. Keep the dashboard private."
        )
        st.link_button(
            "Broker setup guide",
            "https://github.com/utkarshpande5-dot/stock-intelligence-platform/blob/main/OPTIONS.md",
        )


def render(doc):
    st.caption("Private NSE stock options · Long calls and puts · Paper only")
    book = doc.get("options", {})
    live(book)
    if book.get("error"):
        st.warning(book["error"])
    if not book.get("through"):
        if not book.get("error"):
            st.info(
                "Your saved cash report predates the F&O scanner. The next successful After close run prepares the next session’s watchlist."
            )
    else:
        if book.get("due") and not book.get("error"):
            plans(book)
        ledger(book)
    with st.expander("How the paper test works"):
        st.write(
            "Use a completed stock move of 0.5–5% from open to close. Calls require a close in the top quarter of the range and puts the bottom quarter. Prefer liquid, near-the-money contracts with at least a week to expiry after the last planned exit."
        )
        st.write(
            "Pick up to two calls and two puts by previous volume. Model one lot when the premium reaches the previous high plus ₹0.05. Skip an opening gap more than 3% above the trigger. A higher eligible open sets the entry reference."
        )
        st.write(
            "Intraday uses a 20% premium stop. Swing uses 30% and can last three sessions including entry day. Both aim for twice the planned risk after costs. A gap can lose more."
        )
        st.write(
            "Use 0.5% slippage each way, ₹20 brokerage each way and estimated taxes and exchange fees. The timed exit uses the official close with slippage charged separately. If daily prices leave the order of touches unclear, count the stop first, even if the low might precede entry."
        )
        st.caption(
            "These are hypothetical results. Daily prices cannot establish executable quotes or the exact sequence of fills. This is a per-trade comparison with no portfolio allocation."
        )
