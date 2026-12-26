import streamlit as st
import pandas as pd
from services.market_data import load_market_data
from services.scanner import run_screeners
from services.storage import init_db, save_scan, load_latest_scan
from services.news import get_news
from services.analysis import build_trade_plan
from services.ai import generate_ai_commentary

st.set_page_config(page_title="Stock Intelligence Terminal", page_icon="📈", layout="wide")
init_db()

st.title("📈 Stock Intelligence Terminal")
st.caption("Personal NSE + BSE research workspace | End-of-day research MVP")

with st.sidebar:
    st.header("Controls")
    mode = st.selectbox("Data mode", ["Demo data (works immediately)", "Yahoo Finance prototype data"])
    exchanges = st.multiselect("Exchanges", ["NSE", "BSE"], default=["NSE", "BSE"])
    min_price = st.number_input("Minimum price (₹)", min_value=0.0, value=20.0, step=5.0)
    min_volume = st.number_input("Minimum average daily volume", min_value=0, value=50000, step=10000)
    run = st.button("🔍 Run stock scan", type="primary", use_container_width=True)

if run:
    with st.spinner("Loading prices and evaluating screeners..."):
        df = load_market_data(mode, exchanges)
        if not df.empty:
            df = df[(df["close"] >= min_price) & (df["avg_volume"] >= min_volume)]
        results = run_screeners(df)
        if not results.empty:
            save_scan(results)
            st.session_state["scan"] = results
        else:
            st.session_state["scan"] = pd.DataFrame()

scan = st.session_state.get("scan", load_latest_scan())
if scan is None or scan.empty:
    st.info("Run a scan to see qualifying stocks. Demo mode is available immediately; live market feeds are not included.")
    st.subheader("What this MVP includes")
    st.markdown("- Multi-screener matching and ranking\n- Stock detail research page\n- Technical trade-plan calculator\n- News RSS reader\n- TradingView chart embed\n- Manual order-approval workflow placeholder")
else:
    c1, c2, c3 = st.columns(3)
    c1.metric("Stocks qualifying", len(scan))
    c2.metric("Screeners matched", int(scan["match_count"].max()) if len(scan) else 0)
    c3.metric("Average score", f'{scan["score"].mean():.1f}/100' if len(scan) else "—")
    st.subheader("Qualified stocks")
    st.dataframe(scan.sort_values(["score", "match_count"], ascending=False), use_container_width=True, hide_index=True)

    symbols = scan["symbol"].tolist()
    selected = st.selectbox("Open stock research", symbols)
    row = scan[scan.symbol == selected].iloc[0]
    st.divider()
    st.header(f'{row["name"]} ({selected})')
    a, b, c, d = st.columns(4)
    a.metric("Last close", f'₹{row["close"]:.2f}')
    b.metric("1-day change", f'{row["change_pct"]:.2f}%')
    c.metric("Screener matches", int(row["match_count"]))
    d.metric("Research score", f'{row["score"]:.0f}/100')

    st.subheader("Why it qualified")
    st.write(row["matched_screeners"] or "No matches")
    st.subheader("Technical trade plan (illustrative, not a recommendation)")
    plan = build_trade_plan(row)
    p1, p2, p3, p4 = st.columns(4)
    p1.metric("Reference entry", f'₹{plan["entry"]:.2f}')
    p2.metric("Stop-loss", f'₹{plan["stop"]:.2f}')
    p3.metric("Target 1 (1:2)", f'₹{plan["target1"]:.2f}')
    p4.metric("Target 2 (1:3)", f'₹{plan["target2"]:.2f}')
    st.caption("The plan is a rule-based example from the available price data. It is not validated against live order-book liquidity or future prices.")

    st.subheader("TradingView chart")
    tv_symbol = f"{row['exchange']}:{selected}"
    st.components.v1.iframe(
        f"https://www.tradingview.com/widgetembed/?symbol={tv_symbol}&interval=D&hidesidetoolbar=1&symboledit=1&saveimage=1&toolbarbg=f1f3f6&theme=dark&style=1&timezone=Asia%2FKolkata&withdateranges=1&hideideas=1&studies=[]",
        height=520, scrolling=False
    )

    st.subheader("Latest news (RSS search)")
    news = get_news(selected)
    if news:
        for item in news[:8]:
            st.markdown(f"- [{item['title']}]({item['link']}) — {item['source']}")
    else:
        st.caption("No RSS results found. News availability depends on publisher feeds and symbol/company-name matching.")

    st.subheader("AI research commentary")
    st.caption("AI is optional. Add an OpenAI-compatible endpoint and key in Streamlit secrets to enable it.")
    if st.button("Generate AI commentary"):
        with st.spinner("Preparing commentary..."):
            st.write(generate_ai_commentary(row.to_dict(), plan, news))

st.divider()
st.subheader("Angel One order approval")
st.warning("Live order placement is intentionally disabled in this starter build. The next integration must use Angel One's current SmartAPI authentication, registered static IP where required, exchange rules and a separate risk/approval screen.")
st.write("No API credentials are requested or stored by this demo.")
