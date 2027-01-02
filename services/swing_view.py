"""Read-only comparison. Render only after opening the encrypted report."""

import pandas as pd
import streamlit as st

from services.options import matched_swings
from services.swing import RULES, SMC, CAPITAL, drawdown, size, consistency
from services.swing_history import CASH, ANNUAL, OPTIONS, CONSISTENCY, SMC_REPLAY
from services.swing_report import compare_cash


def table(data, cols=None):
    frame = pd.DataFrame(data)
    st.dataframe(frame[cols] if cols else frame, hide_index=True, width="stretch")


def export(data, filename):
    st.download_button(
        "Download CSV",
        pd.DataFrame(data).to_csv(index=False).encode("utf-8-sig"),
        file_name=filename,
        mime="text/csv",
        key="save_" + filename,
    )


def cash_history():
    st.subheader("Cash replay")
    st.caption(
        "Each period starts with ₹5 lakh in cash. Returns are cumulative, including open shares at the last close. No dividends or personal tax."
    )
    period = st.radio("Replay period", ["2024–26", "2013–23"], horizontal=True)
    data = [r for r in CASH if r["Period"] == period]
    if period == "2024–26":
        st.write(
            "**Pullback gained 7.14%** through 29 Dec 2026. It lost 8.10% when slippage rose from 0.10% to 0.30% per side."
        )
    else:
        st.write(
            "**Both rules lost money** through 29 Dec 2023. The pullback had a smaller drawdown."
        )
    table(data, ["Rule", "Return %", "Drawdown %", "Higher slip %"])
    st.caption(
        "Drawdown measures the largest fall from a prior daily high in account value. Higher slip reruns each account at 0.30% per side."
    )
    table(data, ["Rule", "Closed", "Open", "Win %", "Profit factor", "Mean ₹"])
    st.caption(
        "Win rate, profit factor and mean use closed trades only. Rank only uses the same short holding period as Pullback. The existing weekly and monthly portfolios follow different rules."
    )
    with st.expander("Annual returns and corporate actions"):
        table(ANNUAL, ["Year", "Rank only", "Pullback"])
        st.caption(
            "Calendar returns in percent. The accounts restart in January 2024. The last year ends on 29 Dec 2026."
        )
        table(data, ["Rule", "Return %", "With credits %", "Worst ₹"])
        st.caption(
            "Price-only results can overstate losses during a restructuring. The adjusted column adds estimated proceeds for ING Vysya, Majesco and Strides where applicable, without reinvestment. Worst is the price-only result of one closed trade."
        )
    st.caption(
        "Historical NSE prices from the project archive and daily exchange files. Data revisions and daily fills can affect results. These periods were available during earlier research."
    )
    export(CASH, "cash_replay.csv")
    st.subheader("Would a wider stop and longer hold help?")
    st.caption(
        "Same entry rules and risk limits. The alternative uses a 3 ATR stop and up to 30 sessions. Longer positions can leave fewer slots for new entries."
    )
    subset = [r for r in CONSISTENCY if r["Period"] == period]
    table(subset, ["Rule", "Exit limit", "Return %", "Drawdown %", "Higher slip %"])
    table(
        subset, ["Rule", "Exit limit", "Closed", "Positive windows %", "Worst window %"]
    )
    st.caption(
        f"{subset[0]['Windows']:,} overlapping windows of 63 sessions. Each measures the change in account value, including open positions. The windows share data and are not independent trials."
    )
    st.write(
        "A wider stop reduced drawdown in both samples. Neither wider-stop rule was profitable in the recent sample. The 10-session pullback gain also disappeared with higher slippage."
    )
    export(CONSISTENCY, "swing_consistency.csv")


def option_history():
    st.subheader("Option replay")
    st.write(
        "**All three exits lost money** on the full sample under the stop-first assumption."
    )
    st.caption(
        "495 NSE sessions from 1 Jan 2025 to 30 Dec 2026. One lot per filled contract, with no overall funding limit. Values are after model charges and slippage."
    )
    sample = st.selectbox("Compare entries", ["All", "2025", "2026", "Calls", "Puts"])
    data = [r for r in OPTIONS if r["Sample"] == sample]
    table(data, ["Exit", "Pairs", "Mean ₹", "Win %", "Profit factor"])
    table(data, ["Exit", "Net ₹", "Worst ₹", "2× fees mean ₹"])
    st.caption(
        "Net adds individual trade results. Each exit uses the same entries. Double fees keeps the original fills. These are simulated trades with no shared account limit."
    )
    st.warning(
        "Historical ban lists were unverified. Two entries with missing or changed contracts were excluded. Daily prices cannot confirm the order of touches."
    )
    with st.expander("How much does the price sequence matter?"):
        table(data, ["Exit", "Unclear", "Mean ₹", "Favourable mean ₹", "Paths"])
        st.caption(
            "Unclear counts daily bars with an uncertain exit order or a possible low before entry, once per affected trade. The main test counts the stop first. The favourable case allows a low before entry and gives the target priority when possible. Paths counts the resolved favourable cases. This sensitivity keeps the same entries, so different durations can overlap."
        )
        st.caption(
            "The historical run excluded duplicate contract keys from 19 reports. The scanner pauses on an ambiguous file. Some corporate actions may be missing from the archive."
        )
    export(OPTIONS, "option_replay.csv")


def cash_forward(accounts):
    st.subheader("Cash paper accounts")
    if accounts.get("error"):
        st.warning(accounts["error"])
    if not all(accounts.get(k, {}).get("daily") for k in RULES):
        st.info(
            "The first successful swing update starts both accounts in cash. The earliest possible fill is the next trading session."
        )
        return
    summary = []
    for rule in RULES:
        b = accounts[rule]
        nav = b["daily"][-1]["nav"]
        closed = b["closed"]
        summary.append(
            {
                "Rule": rule,
                "P&L ₹": round(nav - CAPITAL, 2),
                "Return %": round(100 * (nav / CAPITAL - 1), 2),
                "Drawdown %": round(100 * drawdown(b), 2),
                "Open": len(b["held"]),
                "Closed": len(closed),
            }
        )
    sample = accounts[RULES[0]]
    st.caption(
        f"₹5 lakh each · {sample['daily'][0]['date']} to {sample['through']} · Includes holdings at the last close"
    )
    table(summary)
    if len(sample["daily"]) > 1:
        chart = pd.DataFrame(
            {
                r: {
                    pd.Timestamp(x["date"]): x["nav"] - CAPITAL
                    for x in accounts[r]["daily"]
                }
                for r in RULES
            }
        )
        st.line_chart(chart, y_label="P&L (₹)", height=230)
    missed = sum(x["missed"] for x in sample["daily"])
    if missed:
        st.warning(
            f"{missed} missed reviews. Only previously recorded plans could fill."
        )
    rule = st.radio("Inspect cash rule", ["Pullback", "Rank only"], horizontal=True)
    account_details(accounts, rule)


def account_details(accounts, rule):
    b = accounts[rule]
    st.markdown(
        f"**{rule}** · Cash ₹{b['cash']:,.2f} · Realised ₹{sum(h['net'] for h in b['closed']):+,.2f}"
    )
    if not accounts.get("error"):
        if b["plan"]:
            st.markdown("**Paper plan for " + b["plan"][0]["due"] + "**")
            for p in b["plan"]:
                with st.container(border=True):
                    a = p["atr"] / 2
                    st.write(
                        f"**{p['symbol']}** · Rank {p['rank']} · Signal on {p['signal']}"
                    )
                    st.write(
                        f"Eligible open ₹{p['price']-a:,.2f} to ₹{p['price']+a:,.2f}"
                    )
                    if rule == SMC:
                        st.caption(
                            f"Internal high ₹{p['level']:,.2f} on {p['pivot_day']} · Confirmed {p['confirmed']} · Prior bearish break {p['prior_break']}"
                        )
                    model = size(p, p["price"], b["cash"])
                    if model:
                        st.write(
                            f"Example entry ₹{model['entry']:,.2f} · {model['qty']} shares"
                        )
                        st.write(
                            f"Stop ₹{model['stop']:,.2f} · Target ₹{model['target']:,.2f} · Planned loss ₹{model['risk']:,.2f}"
                        )
                    else:
                        st.caption(
                            "The example at the signal close cannot fit the position limits."
                        )
            st.caption(
                "Examples assume an opening print equal to the signal close. Paper fills, quantities and levels are recalculated at the open. Gaps can exceed the planned loss."
            )
        else:
            st.info("No new paper entries scheduled for this rule.")
    if b["held"]:
        st.markdown("**Open positions**")
        table(
            [
                {
                    "Stock": h["symbol"],
                    "Since": h["due"],
                    "Shares": h["qty"],
                    "Close ₹": h["mark"],
                    "Stop ₹": round(h["stop"], 2),
                    "Target ₹": round(h["target"], 2),
                    "Sessions": h["sessions"],
                }
                for h in b["held"].values()
            ]
        )
    with st.expander("Trade history and missed fills"):
        if b["closed"]:
            table(
                b["closed"][::-1],
                ["symbol", "due", "end", "net", "reason", "ambiguous"],
            )
            export(b["closed"], "cash_trades_" + rule.replace(" ", "_") + ".csv")
        else:
            st.caption("No closed trades yet.")
        if b["skipped"]:
            table(b["skipped"][::-1], ["symbol", "due", "reason"])
        st.caption("Daily account values")
        export(b["daily"], "daily_" + rule.replace(" ", "_") + ".csv")


def trial_view(trial):
    st.subheader("Cash consistency test")
    st.write(
        "Each rule starts fresh with ₹5 lakh on the same date. The original accounts below keep their earlier history."
    )
    st.caption(
        "10 sessions uses a 1.5 ATR stop. 30 sessions uses 3 ATR. Each targets twice planned risk and keeps the same rupee risk limits."
    )
    if trial.get("error"):
        st.warning(trial["error"])
    if not trial.get("10 sessions"):
        st.info(
            "The first successful 4.4 close starts this comparison. No earlier signals are added."
        )
        return
    accounts = [
        (rule, limit, trial[limit][rule])
        for rule in RULES
        for limit in ("10 sessions", "30 sessions")
    ]
    sample = accounts[0][2]["daily"]
    st.caption(
        f"{sample[0]['date']} to {sample[-1]['date']} · {len(sample)} sessions · {sum(x['missed'] for x in sample)} missed reviews"
    )
    rows = [
        {"Rule": r, "Exit limit": label, **consistency(b)} for r, label, b in accounts
    ]
    table(rows, ["Rule", "Exit limit", "Return %", "Drawdown %", "Closed"])
    if len(sample) >= 63:
        table(
            rows,
            ["Rule", "Exit limit", "Windows", "Positive windows %", "Worst window %"],
        )
        st.caption(
            "Overlapping 63-session changes in account value. A flat window does not count as profitable."
        )
    else:
        st.caption(
            f"{63-len(sample)} more recorded sessions until the first 63-session return. A short run cannot establish consistency."
        )
    with st.expander("Compare account paths and export"):
        full = [
            dict(x, Rule=r, Limit=label) for r, label, b in accounts for x in b["daily"]
        ]
        if len(sample) > 1:
            chart = pd.DataFrame(
                {
                    r
                    + " · "
                    + label: {
                        pd.Timestamp(x["date"]): x["nav"] - CAPITAL for x in b["daily"]
                    }
                    for r, label, b in accounts
                }
            )
            st.line_chart(chart, y_label="P&L (₹)", height=245)
        export(full, "cash_study_daily.csv")
        exits = [
            dict(x, Rule=r, Limit=label)
            for r, label, b in accounts
            for x in b["closed"]
        ]
        if exits:
            export(exits, "cash_study_exits.csv")


def option_forward(book):
    st.subheader("Matched paper entries")
    if book.get("error"):
        st.warning(book["error"])
    active = [p for p in book.get("pairs", []) if p.get("early_test")]
    rows = matched_swings(book)
    if book.get("through"):
        st.caption(
            f"Through {book['through']} · {len(rows)} complete · {len(active)-len(rows)} awaiting exits"
        )
    if not rows:
        st.info(
            "Waiting for a new entry with all three exits settled. Older trades stay in the F&O scanner."
        )
    else:
        summary = []
        for style in ("Intraday", "Swing", "Early rule"):
            values = [r[style + " ₹"] for r in rows]
            summary.append(
                {
                    "Exit": style,
                    "Net ₹": round(sum(values), 2),
                    "Mean ₹": round(sum(values) / len(values), 2),
                    "Win %": round(100 * sum(v > 0 for v in values) / len(values), 1),
                    "Worst ₹": min(values),
                }
            )
        table(summary)
        st.write(
            f"Early rule minus swing ₹{sum(t['Early rule ₹']-t['Swing ₹'] for t in rows):+,.2f} · {sum(t['Early close used'] for t in rows)} early exits"
        )
        st.caption(
            f"{sum(t['Unclear path'] for t in rows)} entries with uncertain price order · {sum(t['Ban list']!='Verified' for t in rows)} unverified ban checks"
        )
        table(
            rows[::-1],
            [
                "Entry date",
                "Stock",
                "Type",
                "Strike",
                "Intraday ₹",
                "Swing ₹",
                "Early rule ₹",
            ],
        )
        export(rows, "matched_options.csv")
    st.caption(
        "The F&O scanner shows pending setups and original positions. Each exit is a separate alternative. Only completed sets count here."
    )


def smc_view(doc):
    st.subheader("Smart Money · NSE cash")
    st.write(
        "A close above a confirmed internal high after a bearish internal break signals a bullish change of character (CHoCH)."
    )
    with st.expander("Entry, exit and indicator settings"):
        st.write(
            "Take up to two of the top 60 eligible momentum stocks when Nifty 50 closes above its 200-session average. Skip continuations and breaks at the same level as the swing high."
        )
        st.write(
            "Next open within half an ATR of the signal close · Stop at 1.5 ATR · Target twice planned risk after costs · Exit by the tenth close."
        )
        st.write(
            "₹5 lakh paper account · Ten holdings maximum · ₹25,000 per stock · ₹1,250 planned loss per entry. Gaps can exceed the stop."
        )
        st.caption(
            "Adapted from [Smart Money Concepts © LuxAlgo](https://www.luxalgo.com/library/indicator/smart-money-concepts-smc/) under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Python uses 252 completed daily candles, 5/50 structure lengths and no confluence filter. History and data can differ from TradingView."
        )
        st.caption(
            "The five-minute Strong Low and Strong High restrictions apply only in F&O scanner."
        )
    forward, replay = st.tabs(["Paper tracking", "Historical replay"])
    with forward:
        accounts = doc.get("smc") or {}
        b = accounts.get(SMC) or {}
        if accounts.get("error"):
            st.warning(accounts["error"])
        if not b.get("daily"):
            st.info(
                "Tracking starts at the next successful new close with version 4.5. Historical results are already available under Historical replay."
            )
        else:
            daily = b["daily"]
            st.write(
                f"**P&L ₹{daily[-1]['nav']-CAPITAL:+,.2f}** · {len(b['held'])} open · {len(b['closed'])} closed"
            )
            st.caption(
                f"{daily[0]['date']} through {b['through']} · Includes holdings at last close · {sum(d['missed'] for d in daily)} missed reviews"
            )
            table([consistency(b)])
            account_details(accounts, SMC)
    with replay:
        st.warning(
            "The daily SMC rule lost money in both historical periods. It remains a paper test."
        )
        period = st.radio(
            "Replay period", ["2024–26", "2013–23"], horizontal=True, key="smc_range"
        )
        rows = [r for r in SMC_REPLAY + CASH if r["Period"] == period]
        table(rows, ["Rule", "Return %", "Drawdown %", "Higher slip %"])
        table(rows, ["Rule", "Closed", "Open", "Win %", "Profit factor", "Mean ₹"])
        st.caption(
            "Cumulative change on ₹5 lakh through 29 December of the final year. All use the same ten-session limit and estimated charges. Slippage is 0.10% per side, raised to 0.30% in the stress test. Open shares count towards return. No dividends or personal taxes."
        )
        r = rows[0]
        st.write(
            f"**SMC consistency** · {r['Positive windows %']}% of {r['Windows']:,} overlapping 63-session windows gained. Worst window {r['Worst window %']:+.2f}%."
        )
        if period == "2013–23":
            st.caption(
                f"The base case values an unpriced ING Vysya holding at zero. Including estimated merger proceeds without reinvestment gives {r['With credits %']:+.2f}%."
            )
        st.caption(
            "Exploratory NSE archive replay. These periods have been used in earlier research. Daily prices cannot validate five-minute option trades."
        )
        export(SMC_REPLAY + CASH, "smart_money_cash.csv")


def forward_comparison(doc):
    st.subheader("Forward comparison · NSE cash")
    st.caption(
        "Only saved paper accounts with the ten-session exit. Smart Money uses the daily cash rule. Historical replays and FYERS trades are separate."
    )
    periods = {"Shared history": None, "Last 21 sessions": 21, "Last 63 sessions": 63}
    span = periods[st.selectbox("Comparison period", list(periods))]
    report = compare_cash(doc, span)
    days = report["days"]
    if not report["results"]:
        table(report["coverage"])
        if any(r["Status"] not in ("Current", "Waiting") for r in report["coverage"]):
            st.warning(
                "Comparison paused. All three rules need a valid value for every close in the period through the saved report date."
            )
        elif not days:
            st.info("Waiting for all three cash accounts to start. No earlier signals are added.")
        else:
            needed = (span or 1) + 1 - len(days)
            st.info(f"Additional shared closes needed for this period · {needed}")
        return

    st.write(f"**{days[0]} to {days[-1]}** · {len(days) - 1} sessions")
    st.caption(
        "Each return starts at that rule’s first closing value in this period. Drawdown starts from the same date. Both include open holdings, estimated fees and 0.10% slippage per side."
    )
    table(report["results"])
    st.caption(
        "Exits count trades closed after the starting close. Holdings carried into the period can affect results. A short run cannot establish consistency."
    )
    st.markdown("**Decision coverage**")
    if any(r["Missed reviews"] or r["Missing open"] for r in report["checks"]):
        st.warning(
            "Some decisions or opening prices were missing. These returns keep the recorded gaps. No replacement trades were added."
        )
    table(report["checks"])
    st.caption(
        "Reviews run from the starting close to the session before the final close. A review with no signal counts as complete. Missing open is the subset of skipped entries without an opening price."
    )


def render(doc):
    st.caption(f"Saved report · {doc['session']} · Research only · No orders")
    market = st.radio(
        "Study", ["Cash stocks", "Stock options", "Smart Money", "Forward comparison"],
        horizontal=True,
    )
    if market == "Forward comparison":
        forward_comparison(doc)
        return
    if market == "Smart Money":
        smc_view(doc)
        return
    cash = market == "Cash stocks"
    with st.expander("How the rules work"):
        if cash:
            st.write(
                "Both accounts use the top 60 eligible NSE momentum ranks while Nifty 50 closes above its 200-session average. Pullback also requires two lower closes followed by a green day that closes above the previous close."
            )
            st.write(
                "Up to two new stocks daily and ten holdings. Next open within half an ATR of the signal close. Limit ₹25,000 per stock and ₹1,250 planned loss. The stop is 1.5 ATR below entry. Target twice the risk after costs or exit at the tenth close."
            )
            st.caption(
                "14-session ATR · 0.10% slippage per side plus estimated charges · Stop first when both levels trade · No dividend or tax credits"
            )
        else:
            st.write(
                "One lot on the same stock option fill. Intraday uses a 20% stop and exits at the official close if still open. Swing uses a 30% stop and up to three sessions. Both target twice the planned risk."
            )
            st.write(
                "Early rule follows Swing. If still open after day one and the close is below entry, it exits at the next open. The original swing continues independently."
            )
            st.caption(
                "0.50% slippage per side plus estimated charges. A gap can exceed the stop. There are no extra entries after an early exit."
            )
    forward, replay = st.tabs(["Paper tracking", "Historical replay"])
    with forward:
        if cash:
            trial_view(doc.get("swing_trial") or {})
            cash_forward(doc.get("swings") or {})
        else:
            option_forward(doc.get("options") or {})
    with replay:
        if cash:
            cash_history()
        else:
            option_history()
