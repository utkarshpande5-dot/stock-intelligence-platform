"""Personal NSE stock-option workspace. Requires the existing report unlock."""

from datetime import datetime, date
from zoneinfo import ZoneInfo
from services import (
    live_paper as lp,
    live_view as lv,
    smc_options as so,
    fyers,
    fyers_view,
    option_quotes as oq,
)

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
    st.subheader("After-close simulation · Intraday vs swing")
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


@st.cache_resource(ttl=3600, max_entries=3, show_spinner=False)
def instruments(provider, day):
    return oq.download(provider)


def settings():
    app_id, secret = fyers_view.config()
    if app_id or secret:
        return "FYERS", (
            fyers_view.credentials(datetime.now(IST)) if app_id and secret else ("", "")
        )
    try:
        provider = st.secrets.get("OPTION_PROVIDER", "")
        if provider not in ("Dhan", "Zerodha"):
            return "", ("", "")
        prefix = "KITE" if provider == "Zerodha" else "DHAN"
        key = "KITE_API_KEY" if prefix == "KITE" else "DHAN_CLIENT_ID"
        return provider, (
            str(st.secrets.get(key, "")).strip(),
            str(st.secrets.get(prefix + "_ACCESS_TOKEN", "")).strip(),
        )
    except Exception:
        return "", ("", "")


@st.fragment(run_every=5)
def fyers_monitor(book):
    if not fyers_view.current(book):
        return
    monitor(book, "FYERS")
    lv.journal(book, datetime.now(IST))


@st.fragment(run_every=10)
def batch_monitor(book, provider):
    monitor(book, provider)


def monitor(book, expected):
    if not fyers_view.current(book):
        return
    provider, keys = settings()
    now = datetime.now(IST)
    if provider != expected or not all(keys):
        st.rerun()
    if not oq.active(now) or book["due"] != now.date().isoformat():
        if now.date().isoformat() == book["due"] and now.hour * 60 + now.minute < 555:
            st.info(
                "Ready for 9:15 am IST. Leave this scanner open and your phone awake."
            )
        else:
            st.info(
                "Outside this watchlist’s regular trading session. Live checks paused."
            )
        return
    carry = [p for p in book["pairs"] if "net" not in p["Swing"]]
    rows = book["plan"] + carry
    recording = provider == "FYERS" and lv.ready()
    if recording:
        rows = lp.watch(lv.vault().rows, book, now.date().isoformat())
    if not rows:
        st.info("No eligible contracts to monitor for this session.")
        return
    if provider == "FYERS" and not recording:
        st.warning("Automatic checks paused until the live paper journal is ready.")
        return
    try:
        master = instruments(provider, now.date())
        selected = {p["token"]: v for p in rows if (v := oq.match(master, p))}
        if provider == "FYERS":
            rotation = st.session_state["fy_rotation"]
            vault = lv.vault()
            if so.check_one(
                rotation,
                keys,
                book,
                master,
                vault.five,
                now,
                clock=lambda: datetime.now(IST),
            ):
                vault.dirty = True
            extra = so.pending(vault.five, book, datetime.now(IST))
            for contract in extra:
                ref = oq.match(master, contract)
                if ref:
                    selected[contract["token"]] = ref
            quotes = rotation.poll(keys, selected)
        else:
            quotes = oq.snapshots(provider, keys, selected)
    except fyers.LimitReached:
        limit_message(st.session_state["fy_rotation"])
        return
    except PermissionError:
        if provider == "FYERS":
            session_rejected()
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
    if provider == "FYERS":
        st.caption(
            f"Panel updated at {now:%H:%M:%S} IST · One contract every 5 seconds while open. "
            f"About {5*len(selected)} seconds per round. Only trades from the last 30 seconds can show signals."
            if selected
            else "No exact contract matches in the FYERS directory."
        )
    else:
        st.caption(
            f"{provider} · Checked at {now:%H:%M:%S} IST · Every 10 seconds while this page is open."
        )
    if recording:
        rotation = st.session_state["fy_rotation"]
        key = rotation.fresh_key
        if key and key in selected:
            p = next((p for p in rows if p["token"] == key), None)
            if p and lp.observe(vault.rows, book, p, quotes[key], now):
                vault.dirty = True
            if so.observe(vault.five, book, key, quotes[key], now):
                vault.dirty = True
        count = sum(bool(lp.fresh(q, now)) for q in quotes.values())
        if count:
            st.success(
                f"Live paper recording · Fresh quotes {count} of {len(selected)}"
            )
        else:
            st.warning("No fresh trades in the last 30 seconds. No new fills.")
        lv.five_levels(rotation, book)
        st.markdown("**Original watchlist · Premium triggers**")
        st.caption(
            "Keep this tab visible and your phone awake. Polling can miss price moves."
        )
    else:
        st.caption(
            "Daily range reference only. A price touch may have occurred earlier."
        )
    if book["ban"] != "Verified":
        st.warning(
            "The trading ban list is unverified. These levels are for simulation only."
        )
    if recording and len(rows) > 1:
        focus = st.selectbox(
            "Show contracts",
            ["All contracts"] + [name(p) for p in rows],
            key="fy_priority_" + book["due"],
            help="The scanner continues to check all contracts.",
        )
        if focus != "All contracts":
            rows = [p for p in rows if name(p) == focus]
    for p in rows:
        with st.container(border=True):
            st.markdown(f"**{name(p)}**")
            if recording:
                lv.card(p, quotes.get(p["token"]), now, p["token"] in selected)
                continue
            result = oq.assess(p, quotes.get(p["token"]), now, "Swing" in p)
            if p["token"] not in selected:
                st.caption("Contract details could not be verified. Signal withheld.")
                continue
            if (
                provider == "FYERS"
                and selected[p["token"]] not in st.session_state["fy_rotation"].checked
            ):
                st.caption("Waiting for the first FYERS check.")
                continue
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


def quote_choices(master, today):
    """Build a selector using only unexpired, unambiguous NSE stock options."""
    groups = {}
    for (_, stock, expiry, strike, side, lot), contract in master.items():
        if not contract or expiry < today.isoformat() or strike <= 0 or lot <= 0:
            continue
        key = (expiry, strike, side)
        choices = groups.setdefault(stock, {})
        choices[key] = None if key in choices else contract
    return {k: v for k, v in groups.items() if any(v.values())}


def quote_check(now, keys):
    st.caption(
        "Check the SBIN share price on NSE once. This creates no signal or paper trade."
    )
    if st.button("Test FYERS quotes", type="primary", width="stretch", key="fy_test"):
        snapshot(keys, ("NSE:SBIN-EQ", None), "SBIN · NSE share")

    st.markdown("**Check a stock option**")
    try:
        with st.spinner("Loading NSE stock options…"):
            groups = quote_choices(instruments("FYERS", now.date()), now.date())
    except Exception:
        st.warning(
            "The FYERS option list is unavailable. You can still test the SBIN quote above."
        )
        # Clicking retries the uncached directory request on the next script run.
        st.button("Retry contract list")
        return
    if not groups:
        st.warning(
            "No unexpired stock options found. You can still test the SBIN quote above."
        )
        return
    stock = st.selectbox(
        "NSE stock", sorted(groups), index=None, placeholder="Type a stock symbol"
    )
    if not stock:
        return
    contracts = groups[stock]
    expiries = sorted({k[0] for k, v in contracts.items() if v})
    expiry = st.selectbox("Expiry", expiries, key="probe_exp_" + stock)
    legs = sorted((k[1], k[2]) for k, v in contracts.items() if k[0] == expiry and v)
    labels = {f"₹{price:g} {kind}": (price, kind) for price, kind in legs}
    choice = st.selectbox(
        "Strike and option type",
        list(labels),
        index=None,
        placeholder="Choose a strike and CE or PE",
        key=f"probe_leg_{stock}_{expiry}",
    )
    if not choice:
        return
    strike, side = labels[choice]
    instrument = contracts[(expiry, strike, side)]
    if st.button("Check option quote", width="stretch", key="fy_option"):
        snapshot(keys, instrument, f"{stock} · {expiry} · ₹{strike:g} {side}")


def snapshot(keys, instrument, label):
    rotation = st.session_state["fy_rotation"]
    try:
        with st.spinner("Checking FYERS…"):
            quote = fyers.check_once(rotation, keys, instrument)
    except fyers.CheckTooSoon:
        st.info("Wait five seconds between manual checks, then tap again.")
        return
    except fyers.LimitReached:
        st.rerun()
    except PermissionError:
        session_rejected()
        return
    except Exception:
        st.warning("No quote received. Check FYERS Market Data access and retry.")
        return
    checked = datetime.now(IST)
    values = oq.trade_values(quote)
    if not values or values[0] > checked:
        st.warning(
            "FYERS returned no usable trade time and price. Try again or choose another instrument."
        )
        return
    stamp, ltp, *_ = values
    st.write(f"**{label}**")
    st.write(f"Last trade ₹{ltp:,.2f} · {stamp:%d %b %Y, %H:%M:%S} IST")
    st.caption(f"One-time check at {checked:%H:%M:%S} IST. Tap again for a new price.")
    if not oq.active(checked):
        st.info(
            "FYERS returned a snapshot outside regular trading hours. Live updates remain paused."
        )
    elif 0 <= (checked - stamp).total_seconds() <= 30 and oq.active(stamp):
        st.success(
            "FYERS quote verified. The last trade was within 30 seconds of this check."
        )
    else:
        st.warning(
            "FYERS responded, but the last trade was stale at the time of this check."
        )


def session_rejected():
    fyers_view.disconnect()
    st.session_state["fy_notice"] = (
        "FYERS rejected this session. Check Market Data access and sign in again."
    )
    st.rerun()


def limit_message(rotation):
    st.warning(
        "FYERS rate limit reached. Checks are paused. Wait for the limit to reset before resuming."
    )
    if st.button("Resume quote checks"):
        rotation.paused = False
        st.rerun()


def live(book):
    provider, keys = settings()
    ready = book.get("due") and not book.get("error")
    if provider == "FYERS":
        lv.start(book)
        st.subheader("Live paper trading")
        st.caption(
            "Automatic during the regular session after FYERS sign-in. Use one tab on the same browser each day."
        )
    monitoring = False
    if provider == "FYERS" and all(keys):
        st.write("**FYERS signed in** · Market data only")
        now = datetime.now(IST)
        rotation = st.session_state["fy_rotation"]
        if st.button("Disconnect FYERS"):
            fyers_view.disconnect()
            st.rerun()
        if rotation.paused:
            limit_message(rotation)
        else:
            if ready and book["due"] == now.date().isoformat():
                monitoring = True
                fyers_monitor(book)
            elif ready:
                st.info(
                    f"Watchlist date {book['due']} · No automatic checks for this session."
                )
            with st.expander("Test FYERS quotes and inspect a stock option"):
                quote_check(now, keys)
    elif provider == "FYERS" and all(fyers_view.config()):
        if notice := st.session_state.pop("fy_notice", None):
            st.warning(notice)
        st.caption(
            "Sign in to see the Test FYERS quotes button and stock option selector."
        )
        fyers_view.sign_in(book)
    elif provider in ("Dhan", "Zerodha") and all(keys):
        st.caption(f"{provider} configured · Session status depends on current quotes")
        if ready:
            batch_monitor(book, provider)
    else:
        if provider == "FYERS":
            st.warning(
                "FYERS setup is incomplete. Check both fields in Streamlit Secrets."
            )
        st.info(
            "Live quotes off. The daily paper test runs without a broker connection."
        )
        fyers_view.setup()
    if provider == "FYERS":
        if not monitoring:
            lv.journal(book, datetime.now(IST))
        with st.expander("How the original watchlist fills work"):
            st.write(
                "Each new FYERS trade observed within 30 seconds can trigger one simulated lot. Skip an opening gap or a first observed trigger above the cap. Only later prints can hit a stop or target. No fills are inferred from earlier highs or lows."
            )
            st.write(
                "Use 0.5% slippage each way and estimated charges. The intraday stop is 20% and the three-session swing stop is 30%. Both target twice the planned loss. Timed exits use official prices from the next successful closing report covering the due date."
            )
            st.caption(
                "Gaps and stale quotes can hide exits. A gap flag also covers late starts and early disconnections. A missing close stays unresolved. Results assume last traded prices, without checking executable size. The separate after-close simulation uses daily candles."
            )
    with st.expander("Phone alerts and optional broker setup"):
        st.write(
            "For a free Kite notification, open the exact option and tap Set alert. Choose a simple alert with last traded price at or above the trigger. Check the opening gap separately. Avoid order triggers."
        )
        st.write(
            "Dhan also offers price alerts. Check that the specific option supports them. Remove unused alerts after the session."
        )
        st.write(
            "Automatic monitoring covers the saved watchlist and open swings. It cannot place orders. Keep the dashboard private."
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
                "No F&O list in this saved report. After close is scheduled for 5:37 pm IST on weekdays. The first successful update prepares the next session’s watchlist."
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
