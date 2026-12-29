"""Research screen for paired crossover exits. No network requests or orders."""
from pathlib import Path
import json
import pandas as pd
import streamlit as st
from screeners.multifactor import MIN_MOMENTUM, MIN_RELATIVE_VOLUME


def num(value):
    return "—" if value is None else f"{value:+.4f}R"


def comparison(data):
    base, pick = data["available"], data["selected"]
    if not base["n"]:
        st.info("No completed pairs with enough factor history.")
        return
    with st.container(border=True):
        st.markdown("**Trend exit · average after costs**")
        st.write(f"Before filters  ·  {base['n']:,} trades  ·  {num(base['mean'])}")
        st.write(f"After filters  ·  {pick['n']:,} trades  ·  {num(pick['mean'])}")
        if pick["n"]:
            st.caption(f"Filtered signal dates from {pick['first']} to {pick['last']} · "
                       f"{pick['dates']:,} dates · {pick['stocks']:,} securities")
            st.write(f"Same filtered entries with ten-day exit  ·  {num(pick['short'])}")
            st.write(f"Trend exit minus ten-day exit  ·  {num(pick['delta'])}")
    if not pick['n']:
        st.info("No completed pair passed all three filters.")
        return
    if pick['mean'] <= 0:
        st.warning("The filtered trend exit did not earn a positive average after assumed costs.")
    elif pick['trimmed'] is not None and pick['trimmed'] <= 0:
        st.warning("The positive mean disappears without the best 1% of trades.")
    with st.expander("Risk and sensitivity", expanded=True):
        st.write(f"Profitable trades {pick['win']:.1f}% · Median {num(pick['median'])} · Worst {num(pick['worst'])}")
        st.write("Double assumed costs  ·  "+num(pick['stress']))
        st.write("Without the best 1%  ·  "+num(pick['trimmed']))
        st.caption("Stress uses the original fills and unit of risk. The outlier check removes the top 1%, rounded up, "
                   "for samples of at least 100 trades. These figures describe individual paper trades.")
    with st.expander("All comparison groups"):
        for title, key in [("Before filters","available"), ("Passed","selected"), ("Failed","excluded")]:
            group = data[key]
            st.write(f"**{title}** · {group['n']:,} trades · Ten-day {num(group['short'])} · Trend {num(group['mean'])}")
        st.caption("Each group uses identical entries for both exits. Only rows with calculable factors qualify. "
                   "Passed and failed groups contain different stocks and dates.")


def archive_view(ex):
    st.markdown("#### Historical replay")
    st.caption("Fixed archive · Prices through 30 Oct 2026. This sample is separate from your daily scan.")
    try:
        data = json.loads(Path(__file__).with_name("factor_archive.json").read_text(encoding="utf-8"))[ex]
    except (OSError, KeyError, ValueError):
        st.info("Historical comparison unavailable. Reinstall the complete 1.8 update.")
        return
    scope = st.selectbox("Signal period", list(data), key="mf_archive_period")
    st.caption({"Shared period":"11 Jul 2025 – 30 Jul 2026 on both exchanges",
                "All available":"Starts after warm-up on each exchange and ends 30 Jul 2026",
                "2026 signals":"1 Jan – 30 Jul 2026"}[scope])
    comparison(data[scope])
    st.caption("This retrospective replay uses the TejHQ daily archive and recorded corporate actions. "
               "The app uses the latest directory and its own provider. Stock coverage, dates and adjustments differ.")
    st.markdown("[Price archive](https://huggingface.co/datasets/tejhq/indian-markets)")


def audit_view(z, session):
    state=z['states']
    st.markdown("#### Session coverage")
    st.write(f"{z['all']['n']:,} completed pairs out of {z['total']:,} reserved trend entries. "
             f"{z['all']['n']-z['available']['n']:,} completed pairs lack enough usable factor history.")
    st.caption(" · ".join(f"{k} {v:,}" for k,v in state.items()) or "No crossover entries")
    gaps=z["gaps"]
    if gaps:
        st.warning("Missing dates can remove whole groups of trades. Compare the signal dates before interpreting averages.")
        with st.expander("Dates to check", expanded=True):
            st.dataframe(pd.DataFrame(gaps).rename(columns={'window':'Sessions','day':'Missing date','count':'Windows affected'}), hide_index=True)
            st.caption("Up to 60 frequent mismatches. Counts refer to the separate 10 and 63-session tests. "
                       "One trade can span several missing dates. Missing prices stay blank.")
    if z['quarters']:
        st.markdown("#### Results by signal quarter")
        st.dataframe(pd.DataFrame(z['quarters']).rename(columns=dict(quarter="Period",eligible="Before",control="Before R",
                     kept="Passed",short="10-day R",trend="Trend R")),hide_index=True)
        st.caption("Before R uses the trend exit before filters. The last two columns cover the same filtered entries.")
    rows=z['detail']
    if not rows:
        return
    with st.expander("Inspect paper entries"):
        st.caption(f"Newest {len(rows):,} of {z['total']:,} records. Totals include all signal dates.")
        options=["All entries","Passed filters","Saved session","Session gaps"]
        view=st.selectbox("Show",options,key="mf_detail")
        if view==options[1]:
            rows=[r for r in rows if r['passed']]
        elif view==options[2]:
            rows=[r for r in rows if r['signal']==session]
        elif view==options[3]:
            rows=[r for r in rows if r['state']=='Check session gap']
        if not rows:
            st.info("No matching examples in the saved detail.")
            return
        cols="signal ticker passed state momentum sma200 close volume short long day entry stop exit out isin".split()
        df=pd.DataFrame(rows).reindex(columns=cols)
        df["ticker"]=df.ticker.str.replace(r'^([=+@-])',r"'\1",regex=True)
        df["passed"]=df["passed"].map({True:"Pass",False:"Fail"}).fillna("Unknown")
        df=df.rename(columns=dict(ticker="Listing",short="10-day R",long="Trend R",volume="Volume ×",
                                  day="Entry date",out="Exit date",exit="Outcome",passed="Filters"))
        st.dataframe(df,hide_index=True)
        st.download_button("Save displayed paper entries",df.to_csv(index=False).encode("utf-8-sig"),
                           f"factors_{rows[0]['ticker'].rsplit('.',1)[-1]}_{session}.csv","text/csv")


def show(doc):
    st.markdown("#### EMA 8 / 32 with three filters")
    st.caption("Long-only paper research · One R is planned risk including assumed costs. No orders.")
    with st.expander("How the test works"):
        st.write(f"Start with EMA 8 crossing above EMA 32. Keep a signal if its momentum score is at least "
                 f"{MIN_MOMENTUM:g}, the close is above its 200-session simple average and volume is at least "
                 f"{MIN_RELATIVE_VOLUME:g}× the previous 20-session average.")
        st.write("Divide the mean of the 126- and 252-bar returns by annualised volatility of 252 daily log returns. "
                 "Use 253 observed closes on one recorded share basis. Older missing dates may lengthen this lookback.")
        st.write("Enter at the next open. Both exits use a stop 1.5 ATR below entry. The short test takes 2R net or "
                 "closes by session 10. The trend test exits at the next open when EMA 8 falls to or below EMA 32, "
                 "or by session 63. The assumed round-trip cost is 0.30%.")
        st.caption("Each listing reserves 63 bars from the original signal even when the filter fails. "
                   "Only pairs with both outcomes count. Gaps can lose more than 1R. Overlapping trades, "
                   "current constituents, missing data and revised prices limit the test. No portfolio sizing or dividends.")
        st.markdown("[Momentum research](https://www.niftyindices.com/indices/equity/strategy-indices/nifty200-momentum-30)"
                    " · [Crossover research](https://www.man.com/insights/need-for-speed-trend-following)")
    ex=st.radio("Exchange",["NSE","BSE"],horizontal=True,key="mf_venue")
    if not doc.get("regime"):
        st.warning("This saved report predates the 1.9 checks. See Data & market regime for the separate replay.")
    else:
        st.caption("For coverage, worst trades and the breadth test, choose Data & market regime.")
    data=doc.get("multi")
    if not data:
        st.info("Your saved scan predates this test. The next successful scan will add rolling results.")
        archive_view(ex)
        return
    if data.get("error"):
        st.warning(data["error"])
        archive_view(ex)
        return
    src=st.radio("Data",["Saved scan","Historical replay"],horizontal=True,key="mf_source")
    if src=="Historical replay":
        archive_view(ex)
        return
    for issue in data["issues"]:
        st.warning(issue)
    if not data["calendar"]:
        st.warning("Session calendar unavailable. Session gaps cannot be fully checked.")
    z=data["exchanges"][ex]
    if z.get("error"):
        st.warning(z["error"])
        return
    st.caption(f"Signals since {data['start']} · Last saved session {doc['session']} · Results use complete windows.")
    comparison(z)
    audit_view(z,doc["session"])
