"""Private dashboard with optional option quotes. No orders or model training in the UI."""

from datetime import date, datetime
from hashlib import sha256
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from services import saved_scan, fyers_view
from services.portfolio import BOOKS, CAPITAL, following, upcoming, statistics

PAGES = ("Portfolios", "Performance", "Trade history", "AI strategy lab", "F&O scanner", "Swing research")


def rupee(x):
    return f"₹{x:,.2f}" if x >= 0 else f"−₹{abs(x):,.2f}"


def pct(x):
    return "Pending" if x is None else f"{x:+.2%}"


def unlock():
    if not saved_scan.FILE.exists():
        fyers_view.disconnect()
        st.session_state.pop("paper_vault", None)
        st.session_state.pop("unlocked_scan", None)
        st.info("Waiting for the first encrypted After close report.")
        return
    blob = saved_scan.FILE.read_bytes()
    version = sha256(blob).hexdigest()
    if st.session_state.get("unlocked_scan", (None,))[0] != version:
        fyers_view.disconnect()
        st.session_state.pop("paper_vault", None)
        st.session_state.pop("unlocked_scan", None)
        with st.form("open_scan", clear_on_submit=True):
            key = st.text_input(
                "Report password",
                type="password",
                max_chars=256,
                help="Use your existing private report password.",
            )
            submit = st.form_submit_button("Open report", type="primary")
        if not submit:
            return
        try:
            doc = saved_scan.unpack(blob, key)
        except Exception:
            st.error("Unable to open the saved report. Check the report password.")
            return
        from services.live_paper import Vault
        st.session_state["paper_vault"] = Vault(key)
        st.session_state["unlocked_scan"] = (version, doc)
        st.rerun()
    if st.sidebar.button("Lock report"):
        fyers_view.disconnect()
        st.session_state.pop("paper_vault", None)
        del st.session_state["unlocked_scan"]
        st.rerun()
    return st.session_state["unlocked_scan"][1]


def table(rows):
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def position_view(doc, day):
    books = doc["books"]
    index, fast, slow = doc["index"]
    st.caption(
        f"{doc['quotes']:,} cash equities · {doc['rank_count']} eligible · Nifty 50 {index:,.2f} · 50-day average {fast:,.2f} · 200-day average {slow:,.2f}"
    )
    for name, title in BOOKS.items():
        b = books[name]
        last = b["daily"][-1]
        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.markdown(
                f"**{rupee(last['nav'])}**  ·  {pct(last['nav']/CAPITAL-1)} since launch"
            )
            st.write(
                f"Daily P&L {rupee(last['change'])}   ·   Available cash {rupee(last['cash']-last['reserve'])}"
            )
            st.caption(
                f"{last['positions']} holdings · {rupee(last['invested'])} invested · {rupee(last['reserve'])} reserved"
            )
            if b["pause"]:
                st.warning(f"Buying paused for {b['pause']} more market sessions.")
            if b["plan"]:
                p = b["plan"]
                n = sum(not x["backup"] for x in p["buys"])
                st.write(
                    f"Plan for {p['due']} open · {len(p['sells'])} exits · up to {n} purchases"
                )
                st.caption(p["reason"])
            elif day.year < 2028:
                try:
                    st.caption(
                        f"Next scheduled review · {upcoming(name,following(day)):%d %b %Y}"
                    )
                except ValueError:
                    st.caption("Awaiting the next NSE calendar.")
    title = st.selectbox("Inspect an account", list(BOOKS.values()))
    b = books[next(k for k, v in BOOKS.items() if v == title)]
    st.subheader("Current holdings")
    if not b["holdings"]:
        st.info(
            "All funds are in cash. The first fill can appear only after a review and the following opening session."
        )
    else:
        table(
            [
                {
                    "Stock": h["symbol"],
                    "Shares": h["shares"],
                    "Entry date": h["entry"],
                    "Entry ₹": round(h["entry_price"], 2),
                    "Close ₹": round(h["mark"], 2),
                    "Value ₹": round(h["shares"] * h["mark"], 2),
                    "Open P&L ₹": round(h["shares"] * h["mark"] - h["cost"], 2),
                }
                for h in b["holdings"].values()
            ]
        )
        st.caption(
            "Open P&L includes buy fees. Dividends are credited separately. Share changes affect quantity and average cost. Entry shows the original fill."
        )
    if b["plan"]:
        p = b["plan"]
        st.subheader("Next opening session")
        st.write(
            f"Decision on {p['signal']} · Fill date {p['due']} · {p['slots']} slots"
        )
        if p["sells"]:
            st.write(
                "Planned exits · "
                + ", ".join(b["holdings"][k]["symbol"] for k in p["sells"])
            )
        if p["buys"]:
            table(
                [
                    {
                        "Stock": o["symbol"],
                        "Rank": o["rank"],
                        "Max shares": o["qty"],
                        "Signal ₹": o["price"],
                        "Purpose": "Backup" if o["backup"] else "Planned",
                    }
                    for o in p["buys"]
                ]
            )
            st.caption(
                "Opening prices, corporate actions and available cash determine simulated fills. Backups fill vacancies only."
            )
        elif not p["sells"]:
            st.caption("No changes planned.")
    with st.expander("Portfolio rules and assumptions"):
        st.write(
            "Each account starts with ₹5,00,000. Weekly and monthly reviews use the final NSE session of the period. A close at or below the Nifty 50’s 200-day average targets cash."
        )
        st.write(
            "Rank the liquid universe on six- and twelve-month returns divided by volatility. Keep eligible holdings through rank 60. Fill up to 20 positions with 5% allocations at entry."
        )
        st.write(
            "Risk controls change new allocations to 2.5–6.25% by volatility. The account uses 10 slots unless the index is above its 50-day average and that average exceeds the 200-day average. A 12% closing decline triggers next-open exits and a 20-session pause."
        )
        st.write(
            "Each side includes 0.10% slippage and model fees. Sell fees include ₹15.93 per disposal. Dividends enter cash on the ex-date. The simplified 20% realised-gain reserve stays in equity until the March debit. Individual tax and actual fills can differ."
        )


def performance(doc):
    tri = doc["tri"]
    first = doc["books"]["monthly"]["daily"][0]["date"]
    st.write(f"From {first} · Each account starts with {rupee(CAPITAL)}")
    series = {}
    rows = []
    goals = []
    for k, title in BOOKS.items():
        b = doc["books"][k]
        stats = statistics(b, tri)
        gap = stats["excess"]
        rows.append(
            {
                "Portfolio": title,
                "Net return": pct(stats["total"]),
                "Maximum drawdown": f"{stats['drawdown']:.2%}",
                "Dividends": rupee(b["dividends"]),
                "Model tax paid": rupee(b["paid"]),
            }
        )
        goals.append(
            {
                "Portfolio": title,
                "Annualised": pct(stats["cagr"]),
                "Annualised lead": "Pending" if gap is None else f"{gap*100:+.2f} pp",
                "Targets": (
                    "Pending"
                    if gap is None
                    else (
                        "Met"
                        if stats["cagr"] > 0.20
                        and stats["drawdown"] < 0.20
                        and gap > 0.05
                        else "Missed"
                    )
                ),
            }
        )
        series[title] = pd.Series({r["date"]: r["nav"] for r in b["daily"]})
    table(rows)
    df = pd.DataFrame(series)
    label = "Nifty 500 TRI"
    complete = all(tri.get(d) for d in df.index)
    st.markdown(f"**{label}** · {pct(stats['benchmark'])} since launch")
    if complete:
        df[label] = [CAPITAL * tri[d] / tri[first] for d in df.index]
    else:
        st.info(
            "Missing total-return levels will be checked again on the next run. The benchmark chart needs every date."
        )
    if len(df) > 1:
        df.index = pd.to_datetime(df.index)
        st.line_chart(df, y_label="Value in ₹")
    else:
        st.caption("The performance chart opens after the second valuation.")
    st.caption(
        "Portfolio equity includes ex-date dividends, simulated costs and paid model tax. The gross Nifty 500 TRI reinvests dividends and has no portfolio fees or tax. Both start on the same date."
    )
    st.subheader("Research targets")
    st.caption(
        "After one year · Annualised growth above 20% · Drawdown below 20% · Annualised lead over TRI above 5 percentage points"
    )
    table(goals)
    st.subheader("Daily valuations")
    label = st.selectbox("Account", list(BOOKS.values()))
    b = doc["books"][next(k for k, v in BOOKS.items() if v == label)]
    data = pd.DataFrame(b["daily"]).iloc[::-1].copy()
    data["Nifty 500 TRI"] = data["date"].map(tri)
    st.dataframe(data.round(4), hide_index=True, width="stretch")
    st.download_button(
        "Download daily values",
        data.to_csv(index=False),
        "daily_values.csv",
        "text/csv",
    )


def trades(doc):
    choice = st.selectbox("Account", ["All accounts", *BOOKS.values()])
    rows = [
        dict(account=BOOKS[k], **t)
        for k, b in doc["books"].items()
        if choice in ("All accounts", BOOKS[k])
        for t in b["trades"]
    ]
    if not rows:
        st.info(
            "No paper transactions yet. Planned changes appear under Portfolios until an opening price is confirmed."
        )
        return
    df = pd.DataFrame(rows).sort_values("date", ascending=False, kind="stable")
    query = st.text_input("Find a stock").strip()
    if query:
        df = df[df.symbol.str.contains(query, case=False, regex=False)]
    st.caption(
        "All amounts in rupees. Realised P&L includes buy and sell costs. Dividend credits and model tax appear separately."
    )
    st.dataframe(df.round(4), hide_index=True, width="stretch")
    st.download_button(
        "Download displayed transactions",
        df.to_csv(index=False),
        "paper_history.csv",
        "text/csv",
    )


def laboratory(doc):
    st.caption("Independent historical research · Daily refit · No portfolio changes")
    lab = doc["lab"]
    if "error" in lab:
        st.info(lab["error"])
    else:
        st.subheader("Learned conditions")
        for line in lab["conditions"]:
            st.write("• " + line)
        if not lab["conditions"]:
            st.write("No useful split found.")
        st.caption(
            f"Training outcomes through {lab['train_end']} · Later test {lab['test_start']} to {lab['test_end']}"
        )
        test = lab["test"]["mean"]
        if (
            test is None
            or test <= 0
            or test <= lab["all"]["mean"]
            or any((lab[k]["mean"] or 0) <= 0 for k in ("early", "late"))
        ):
            st.warning(
                "The rule failed a later test or lacked evidence. It stays in research."
            )
        else:
            st.info(
                "Positive across this test. Any change to the fixed rules requires a separate review."
            )
        table(
            [
                {
                    "Sample": label,
                    "Trades": lab[k]["trades"],
                    "Signal dates": lab[k]["dates"],
                    "Mean net": pct(lab[k]["mean"]),
                    "Profitable": (
                        "—" if lab[k]["wins"] is None else f"{lab[k]['wins']:.1%}"
                    ),
                }
                for k, label in [
                    ("train", "Training rule"),
                    ("all", "Later baseline"),
                    ("test", "Later rule"),
                    ("early", "First half"),
                    ("late", "Second half"),
                ]
            ]
        )
        st.caption(
            "A small decision tree selects one branch using earlier data. Eligible stocks are sampled ten sessions apart. The model measures next open through session ten, including estimated fees and slippage on ₹25,000. It excludes dividends, flagged windows and incomplete outcomes. Dates overlap across reports. A trade average is distinct from a portfolio return."
        )
    with st.expander("Last 60 research updates"):
        if doc["lab_history"]:
            table(doc["lab_history"][::-1])
        else:
            st.caption("No completed updates.")


def main():
    st.set_page_config(
        page_title="Stock Intelligence Terminal", page_icon="📈", layout="wide"
    )
    if "auth_code" in st.query_params or "state" in st.query_params:
        fyers_view.callback()
        return
    st.sidebar.header("Stock Intelligence")
    page = st.sidebar.radio("Workspace", PAGES)
    st.sidebar.caption(
        "NSE cash and stock options · Version 4.5\n\nPaper only · Orders disabled"
    )
    st.title(page)
    if page != PAGES[4]:
        st.caption("After close · Weekdays at 5:37 pm IST · Paper research")
    else:
        st.caption(
            "FYERS live quotes · Private sign-in · Paper trading only"
        )
    doc = unlock()
    if doc is None:
        if page == PAGES[4]:
            st.caption("Open the report and sign in to see the Test FYERS quotes button.")
        return
    if page == PAGES[4]:
        from services.option_view import render

        render(doc)
        return
    if page == "Swing research":
        from services.swing_view import render

        render(doc)
        return
    if doc.get("paper_version") != 4:
        st.info(
            f"The saved report from {doc['session']} predates these portfolios. The next successful After close update will open each account with ₹5,00,000 in cash."
        )
        for title in BOOKS.values():
            st.write("• " + title)
        return
    day = date.fromisoformat(doc["session"])
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    st.markdown(f"**Session {day:%d %b %Y}** · Saved {doc['saved']}")
    if day.year >= 2028 or day == date(2027, 12, 31):
        st.warning("The NSE calendar needs an update.")
    elif following(day) < now.date() or (
        following(day) == now.date() and now.hour >= 18
    ):
        st.warning(
            "A newer close may be available. Check the After close workflow before relying on these values."
        )
    missed = sorted(
        {
            r["date"]
            for b in doc["books"].values()
            for r in b["daily"]
            if r["note"] == "Review missed"
        }
    )
    if missed:
        st.warning(
            f"{len(missed)} review dates missed. Last missed review on {missed[-1]}. No trades were added after the fact."
        )
    if page == PAGES[0]:
        position_view(doc, day)
    elif page == PAGES[1]:
        performance(doc)
    elif page == PAGES[2]:
        trades(doc)
    else:
        laboratory(doc)


if __name__ == "__main__":
    main()
