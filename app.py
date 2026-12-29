"""Stock Intelligence Terminal • tablet-friendly end-of-day price check.

Install the strategy upgrade over version 1.8. This uses the original services,
screeners and requirements. No order endpoint, account or API key is needed.
"""
from datetime import datetime, time, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import streamlit as st

from services.market_data import demo_data
from services.scanner import run_screeners
from services.storage import init_db, save_scan
from services.analysis import build_trade_plan
from services.ai import generate_ai_commentary
from services.news import get_news


IST = ZoneInfo("Asia/Kolkata")
DEMO = "Demo data (works immediately)"
YAHOO = "Yahoo Finance prototype data"
MARKET = "Market scanner · 7 rules"
SAVED = "Daily report"
SWING = "Swing strategy"
LAB = "AI strategy lab"
CONTEXT = "Market & sectors"
LEDGER = "Trade history"
FUND = "Fund accumulation"
GREEN = "First green"
TREND = "Trend formula"
MULTI = "Multi-factor test"
AUDIT = "Data & market regime"
UNIVERSE = Path(__file__).parent / "data" / "universe.csv"
# Exchange security codes and vendor tickers can differ.
BSE_NAMES = {"500325": "RELIANCE", "532454": "BHARTIARTL"}
MIN_SESSIONS = 200
# Delay same-day bars to reduce the risk of including an unfinished candle.
PUBLICATION_BUFFER = time(16, 30)


def session_limit(now):
    return now.date() - timedelta(days=int(now.time() < PUBLICATION_BUFFER))


def listings(exchanges, extra_bse):
    if not UNIVERSE.is_file():
        raise ValueError("Missing data/universe.csv. Restore the watchlist in GitHub.")
    data = pd.read_csv(UNIVERSE, dtype=str, keep_default_na=False)
    if not {"symbol", "name", "exchange"}.issubset(data.columns):
        raise ValueError("The watchlist needs symbol, name and exchange columns.")
    data = data[["symbol", "name", "exchange"]].copy()
    for col in ("symbol", "exchange"):
        data[col] = data[col].str.upper().str.strip()
    if extra_bse and "BSE" in exchanges:
        data.loc[len(data)] = ["TCS", "Tata Consultancy Services", "BSE"]
    data = data[data.exchange.isin(exchanges)].copy()
    mask = data.exchange.eq("BSE")
    data.loc[mask, "symbol"] = data.loc[mask, "symbol"].replace(BSE_NAMES)
    if not data.symbol.str.fullmatch(r"[A-Z0-9&.\-]+").all():
        raise ValueError("The watchlist contains an empty or invalid symbol.")
    data["ticker"] = data.symbol + data.exchange.map({"NSE": ".NS", "BSE": ".BO"})
    return data.drop_duplicates("ticker").to_dict("records")


@st.cache_data(ttl=600, max_entries=200, show_spinner=False)
def history(ticker, cutoff):
    # Retain the cutoff in the cache key across the 16:30 IST change.
    import yfinance as yf
    bars = yf.Ticker(ticker).history(
        period="1y", interval="1d", auto_adjust=False, actions=False, timeout=10
    )
    if bars is None or bars.empty:
        raise ValueError("No prices returned")
    return bars


def clean_bars(raw, cutoff):
    # Single-ticker data may still arrive with more than one column level.
    frame = raw.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        for level in range(frame.columns.nlevels):
            labels = frame.columns.get_level_values(level)
            if {"High", "Low", "Close", "Volume"}.issubset(labels):
                frame.columns = labels
                break
    if not frame.columns.is_unique:
        raise ValueError("Ambiguous price columns")
    required = ["High", "Low", "Close", "Volume"]
    frame = frame[required + [k for k in ("Open","Stock Splits","Dividends") if k in frame]].apply(pd.to_numeric, errors="coerce")
    dates = pd.to_datetime(frame.index, errors="coerce")
    if dates.tz is not None:
        dates = dates.tz_convert(IST).tz_localize(None)
    frame.index = dates.normalize()
    frame = frame[frame.index <= pd.Timestamp(cutoff)].sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]
    good = (np.isfinite(frame[required]).all(axis=1) & (frame.Low > 0)
            & (frame.Volume > 0) & frame.Close.between(frame.Low, frame.High))
    return frame.loc[good]


def indicators(bars):
    close = bars.Close
    last, previous = float(close.iloc[-1]), float(close.iloc[-2])
    prev = close.shift()
    tr = pd.concat([bars.High - bars.Low, (bars.High - prev).abs(),
                    (bars.Low - prev).abs()], axis=1).max(axis=1)
    # Wilder's 14-period ATR, seeded with the first 14 true ranges.
    atr = float(tr.iloc[:14].mean())
    for value in tr.iloc[14:]:
        atr = (13 * atr + value) / 14
    values = dict(close=last, prev_close=previous,
                  change_pct=(last / previous - 1) * 100,
                  avg_volume=float(bars.Volume.tail(20).mean()),
                  high_20=float(bars.High.tail(20).max()),
                  low_20=float(bars.Low.tail(20).min()), atr=atr)
    for span in (20, 50, 200):
        values[f"ema{span}"] = float(close.ewm(span=span, adjust=False).mean().iloc[-1])
    return values


def fetch_quotes(watch, now, reader):
    """Return ready rows and one audit entry for EVERY requested listing."""
    cutoff = session_limit(now)
    audit, ready = [], []
    for item in watch:
        record = dict(ticker=item["ticker"], exchange=item["exchange"],
                      date=None, close=None, sessions=0, status="No prices returned")
        audit.append(record)
        if item["exchange"] == "BSE" and item["symbol"].isdigit():
            record["status"] = "BSE code needs a Yahoo ticker"
            continue
        try:
            raw = reader(item["ticker"], cutoff)
            if raw is None or raw.empty:
                continue
            bars = clean_bars(raw, cutoff)
            record["sessions"] = len(bars)
            if bars.empty:
                record["status"] = "No usable completed sessions"
                continue
            day = bars.index[-1].date()
            record.update(date=day, close=float(bars.Close.iloc[-1]))
            if len(bars) < MIN_SESSIONS:
                record["status"] = f"Short history · need {MIN_SESSIONS}"
            elif (now.date() - day).days > 4:
                record["status"] = "Price over 4 days old"
            else:
                values = indicators(bars)
                ready.append(dict(**item, **values, as_of=day.isoformat()))
                record["status"] = "Ready"
        except Exception as exc:
            # Keep a bad symbol or rate limit from discarding other listings.
            if isinstance(exc, ValueError) and str(exc) == "No prices returned":
                continue
            record["status"] = "Unable to load · " + type(exc).__name__
    latest = max((r["date"] for r in audit if r["date"]), default=None)
    if latest:
        for entry in audit:
            if entry["status"] == "Ready" and entry["date"] != latest:
                entry["status"] = "Behind latest session"
        ready = [r for r in ready if r["as_of"] == latest.isoformat()]
    return pd.DataFrame(ready), pd.DataFrame(audit)


def evaluate(mode, exchanges, price, volume, extra_bse, now):
    if mode == DEMO:
        data = demo_data()
        data = data[data.exchange.isin(exchanges)].copy()
        data["ticker"] = data.exchange + ":" + data.symbol
        data["as_of"] = "Synthetic"
        audit = data[["ticker", "exchange", "close"]].copy()
        audit["status"] = "Ready"
    else:
        data, audit = fetch_quotes(listings(exchanges, extra_bse), now, history)
    if audit.empty:
        raise ValueError("No watchlist entries for these exchanges. Check data/universe.csv.")
    eligible = data
    if not data.empty:
        eligible = data[(data.close >= price) & (data.avg_volume >= volume)]
    qualified = run_screeners(eligible)
    audit.loc[audit.status.eq("Ready"), "status"] = "Below price or volume filter"
    if not eligible.empty:
        audit.loc[audit.ticker.isin(eligible.ticker), "status"] = "No rule matched"
    if not qualified.empty:
        qualified["source"] = mode
        audit.loc[audit.ticker.isin(qualified.ticker), "status"] = "Qualified"
    return data, audit, qualified, len(eligible)


def show_audit(audit, count, demo):
    st.subheader("Price check")
    parts = []
    for ex in ("NSE", "BSE"):
        rows = audit[audit.exchange == ex]
        if not rows.empty:
            usable = rows.status.isin(["Qualified", "No rule matched", "Below price or volume filter"])
            parts.append(f"{ex} **{usable.sum()}/{len(rows)}** ready")
    st.markdown("   ·   ".join(parts))
    if count < len(audit):
        st.warning(f"{len(audit) - count} of {len(audit)} listings excluded before screening. See Status below.")
    cols = ["ticker", "status", "close"] if demo else ["ticker", "status", "date", "close", "sessions"]
    view = audit[cols].rename(columns={"ticker": "Listing", "status": "Status", "date": "Session",
                                      "close": "Close (₹)", "sessions": "Days"})
    st.dataframe(view, hide_index=True,
                 column_config={"Close (₹)": st.column_config.NumberColumn(format="%.2f")})
    if not demo:
        st.caption("Days counts usable daily bars. Screening requires 200 for EMA 200. "
                   "Compare the session date with the latest exchange close. Yahoo can lag or omit data.")


@st.cache_data(ttl=1800, max_entries=100, show_spinner=False)
def headlines(name):
    return get_news(name)


def research(result, demo, custom=False):
    # Rows are keyed by venue too, so TCS on BSE never opens TCS on NSE.
    selected = st.selectbox("Open stock research", result.ticker.tolist())
    row = result[result.ticker == selected].iloc[0]
    st.subheader(f"{row['name']} · {row['exchange']}")
    st.write(row["matched_screeners"])
    if not custom:
        st.caption("These are three example rules. The 20D breakout label means within 1.5% of the 20-session high.")
    plan = build_trade_plan(row)
    with st.expander("Illustrative trade plan"):
        st.caption("Calculated from the displayed close and volatility. These levels are untested. "
                   "No order will be placed.")
        left, right = st.columns(2)
        left.metric("Reference entry", f"₹{plan['entry']:,.2f}")
        right.metric("Stop-loss", f"₹{plan['stop']:,.2f}")
        left.metric("Target 1 (1:2)", f"₹{plan['target1']:,.2f}")
        right.metric("Target 2 (1:3)", f"₹{plan['target2']:,.2f}")
    if demo:
        st.caption("The demo uses synthetic prices. Switch to Yahoo Finance for external charts, news and optional AI.")
        return
    symbol = quote(f"{row['exchange']}:{row['symbol']}", safe="")
    st.link_button("Open in TradingView", f"https://www.tradingview.com/chart/?symbol={symbol}")
    if st.checkbox("Show chart here"):
        url = (f"https://www.tradingview.com/widgetembed/?symbol={symbol}&interval=D&theme=dark"
               "&timezone=Asia%2FKolkata&withdateranges=1")
        if hasattr(st, "iframe"):
            st.iframe(url, height=460)
        else:
            st.components.v1.iframe(url, height=460, scrolling=False)
    if st.checkbox("Load news and optional AI commentary"):
        news = headlines(row["name"])
        if not news:
            st.caption("No headlines returned. The feed may be unavailable.")
        for story in news[:8]:
            if urlsplit(story["link"]).scheme == "https":
                st.link_button(story["title"][:120] or "News article", story["link"])
        if st.button("Generate AI commentary"):
            try:
                st.write(generate_ai_commentary(row.to_dict(), plan, news))
            except Exception:
                st.info("AI unavailable. Check the private server configuration.")


def main():
    st.set_page_config(page_title="Stock Intelligence Terminal", page_icon="📈", layout="wide")
    st.title("Stock Intelligence Terminal")
    st.caption("NSE + BSE  /  Cash equities  /  End-of-day research  ·  Version 1.9")
    st.sidebar.header("Controls")
    mode = st.sidebar.selectbox("Data mode", [DEMO, YAHOO, MARKET, SAVED, SWING, LAB, CONTEXT, LEDGER, FUND, GREEN, TREND, MULTI, AUDIT])
    if mode in (SAVED, SWING, LAB, CONTEXT, LEDGER, FUND, GREEN, TREND, MULTI, AUDIT):
        from services.report_view import panel
        st.sidebar.caption("Read-only · Angel One orders disabled")
        panel(research, datetime.now(IST), mode)
        return
    st.session_state.pop("last_hour_check", None)
    st.session_state.pop("unlocked_scan", None)
    with st.sidebar:
        exchanges = st.multiselect("Exchanges", ["NSE", "BSE"], default=["NSE", "BSE"])
        if mode == MARKET:
            from services.market_panel import panel
            st.caption("Personal research · Angel One orders disabled")
        extra_bse = False
        if mode == YAHOO and "BSE" in exchanges:
            extra_bse = st.checkbox("Include TCS on BSE as a data check", value=True)
        price = st.number_input("Minimum price (₹)", min_value=0.0, value=20.0, step=5.0)
        volume = st.number_input("Minimum average daily volume", min_value=0, value=50000, step=10000)
        if mode != MARKET:
            run = st.button("🔍 Run stock scan", type="primary", disabled=not exchanges)
            st.caption("Three example screeners · Angel One orders disabled")
    if mode == MARKET:
        st.session_state.pop("checked_scan", None)
        panel(exchanges, price, volume, datetime.now(IST), session_limit, clean_bars, indicators, research)
        return
    demo = mode == DEMO
    if demo:
        st.warning("Demo mode · Synthetic prices and scores. Do not trade on these results.")
    else:
        st.info("Yahoo Finance · Sample watchlist from data/universe.csv. Prices may be delayed. "
                "Today's bar is excluded before 4:30 pm IST. Downloads are cached for 10 minutes.")
    now = datetime.now(IST)
    key = (mode, tuple(exchanges), price, volume, extra_bse, session_limit(now))
    state = st.session_state
    if state.get("scan_settings") != key or run:
        state.pop("checked_scan", None)
        state["scan_settings"] = key
    if not exchanges:
        st.info("Choose at least one exchange.")
        return
    if run:
        try:
            with st.spinner("Checking price history and applying your filters…"):
                data, audit, qualified, passing = evaluate(mode, exchanges, price, volume, extra_bse, now)
                state["checked_scan"] = (data, audit, qualified, passing, now.strftime("%d %b %Y · %H:%M IST"))
        except (ValueError, OSError) as exc:
            st.error(f"Scan could not run. {exc}")
            return
        if not qualified.empty:
            try:
                init_db()
                save_scan(qualified)
            except Exception:
                st.warning("Results are visible, but the local history could not be saved.")
    if "checked_scan" not in state:
        st.write("Tap **Run stock scan** to check the selected exchanges and see each listing's status.")
        return
    data, audit, qualified, passing, checked = state["checked_scan"]
    st.caption(f"Checked {checked} · {len(audit)} listings requested · {passing} passed the price and volume filters")
    if not demo:
        show_audit(audit, len(data), demo=False)
    if data.empty:
        st.error("No usable price histories. No rules ran. Check the status table and try again later.")
        return
    if not passing:
        st.info("Prices loaded, but no eligible listing passed both price and volume filters.")
    elif qualified.empty:
        st.info(f"Screening completed. None of the {passing} eligible listings matched a rule.")
    else:
        a, b, c = st.columns(3)
        a.metric("Listings qualifying", len(qualified))
        b.metric("Most rules matched by one listing", int(qualified.match_count.max()))
        c.metric("Average score", f"{qualified.score.mean():.1f}/100")
        st.subheader("Qualified stocks")
        st.caption("Each exchange listing is scored separately. The score is a rule-based ranking, not a probability.")
        view = qualified[["ticker", "score", "match_count", "close", "change_pct", "matched_screeners"]].copy()
        view.columns = ["Listing", "Score", "Matches", "Close (₹)", "Change (%)", "Rules"]
        st.dataframe(view, hide_index=True, column_config={
            "Close (₹)": st.column_config.NumberColumn(format="%.2f"),
            "Score": st.column_config.NumberColumn(format="%.0f"),
            "Change (%)": st.column_config.NumberColumn(format="%.2f"),
        })
        with st.expander("All indicators"):
            st.dataframe(qualified, hide_index=True)
        research(qualified, demo)
    if demo:
        with st.expander("All demo listings"):
            show_audit(audit, len(data), demo=True)


if __name__ == "__main__":
    main()
