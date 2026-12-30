"""Cash share directory and completed prices."""
from io import BytesIO

import pandas as pd
import requests
import streamlit as st


MASTER = "https://images.dhan.co/api-data/api-scrip-master-detailed.csv"
SAMPLE = ("RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS", "ICICIBANK.NS",
          "RELIANCE.BO", "TCS.BO", "HAL.NS", "LT.NS", "BEL.NS")


def parse_master(data, today):
    fields = ["EXCH_ID", "SEGMENT", "INSTRUMENT_TYPE", "INSTRUMENT", "ISIN", "UNDERLYING_SYMBOL",
              "DISPLAY_NAME", "SERIES", "SECURITY_ID"]
    stocks = []
    for part in pd.read_csv(data, usecols=fields, dtype=str, keep_default_na=False, chunksize=25000):
        mask = (part.EXCH_ID.isin(["NSE","BSE"]) & (part.SEGMENT == "E")
                & (part.INSTRUMENT == "EQUITY") & (part.INSTRUMENT_TYPE == "ES")
                & part.ISIN.str.fullmatch(r"INE[A-Z0-9]{4}01[A-Z0-9]{3}")
                & ~part.SERIES.isin(["NS", "NT"]) & ~part.UNDERLYING_SYMBOL.str.contains("NSETEST")
                & part.UNDERLYING_SYMBOL.str.fullmatch(r"[A-Z0-9&.\-]+"))
        stocks.append(part.loc[mask].copy())
    out = pd.concat(stocks, ignore_index=True).rename(columns={
        "ISIN":"isin", "UNDERLYING_SYMBOL":"symbol", "DISPLAY_NAME":"name",
        "SERIES":"series", "EXCH_ID":"exchange", "SECURITY_ID":"code"})
    out = out[["symbol","name","exchange","isin","series","code"]].drop_duplicates()
    out["ticker"] = out.symbol + out.exchange.map({"NSE":".NS","BSE":".BO"})
    if out.ticker.duplicated().any() or out.empty:
        raise ValueError("Ambiguous or empty directory")
    return out.sort_values(["symbol","exchange"],ascending=[True,False]).reset_index(drop=True)


@st.cache_data(ttl=6*3600, max_entries=3, show_spinner=False)
def directory(today):
    r = requests.get(MASTER, timeout=(8,40))
    r.raise_for_status()
    return parse_master(BytesIO(r.content), today)


def choose_list(directory_df, exchanges, mode, selection, primary):
    names = directory_df[directory_df.exchange.isin(exchanges)].copy()
    if mode == "Starter check":
        names = names[names.ticker.isin(SAMPLE)]
    elif mode == "Select listings":
        names = names[names.ticker.isin(selection)]
    elif primary:
        names = names.sort_values("exchange",ascending=False).drop_duplicates("isin")
    # Prioritise established traded series. No claim that all symbols have Yahoo coverage.
    names = names.assign(group=~names.series.isin(["EQ","A","B"]))
    return names.sort_values(["group","symbol","exchange"]).drop(columns="group").to_dict("records")


@st.cache_data(ttl=1800, max_entries=100, show_spinner=False)
def daily(ticker, cutoff):
    import yfinance as yf
    frame = yf.Ticker(ticker).history(period="5y", interval="1d", auto_adjust=False,
                                      actions=True, timeout=10)
    if frame is None or frame.empty:
        raise ValueError("Empty price history")
    return frame


def check(item, today, cutoff, min_price, min_volume, clean, indicators,
          reader=daily, recorder=None):
    row = dict(item, session="", days=0, close=None, status="No price history")
    try:
        raw = reader(item["ticker"], cutoff)
        if raw is None or raw.empty:
            return row
        bars = clean(raw, cutoff)
        if bars.empty:
            row["status"] = "No complete bars"
            return row
        day = bars.index[-1].date()
        row.update(days=len(bars), session=day.isoformat(), close=float(bars.Close.iloc[-1]))
        if recorder is not None:
            recorder(item,bars)
        if (today-day).days > 4:
            row["status"] = "Stale data"
            return row
        if len(bars) < 200:
            row["status"] = "Short history · need 200"
            return row
        row.update(indicators(bars))
        if row["close"] < min_price or row["avg_volume"] < min_volume:
            row["status"] = "Below price or volume filter"
            return row
        row["status"] = "Checked"
    except Exception as exc:
        row["status"] = "Unavailable · " + type(exc).__name__
    return row
