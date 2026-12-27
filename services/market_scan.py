"""Directory, price adapters, dated overrides, and transparent ranking."""
from datetime import date
from io import BytesIO
import re

import numpy as np
import pandas as pd
import requests
import streamlit as st

from screeners.personal import FACTS, NAMES, YES, NO, rules

MASTER = "https://images.dhan.co/api-data/api-scrip-master-detailed.csv"
SAMPLE = ("RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS", "ICICIBANK.NS",
          "RELIANCE.BO", "TCS.BO", "HAL.NS", "LT.NS", "BEL.NS")


def parse_master(data, today):
    fields = ["EXCH_ID", "SEGMENT", "INSTRUMENT_TYPE", "INSTRUMENT", "ISIN", "UNDERLYING_SYMBOL",
              "DISPLAY_NAME", "SERIES", "SM_EXPIRY_DATE", "SECURITY_ID"]
    stocks, universe = [], set()
    for part in pd.read_csv(data, usecols=fields, dtype=str, keep_default_na=False, chunksize=25000):
        # Only use the NSE stock futures group to identify eligible cash underlyings for rule 3.
        eligible = part[(part.EXCH_ID == "NSE") & (part.INSTRUMENT == "FUTSTK")
                        & (part.SM_EXPIRY_DATE >= today.isoformat())]
        universe.update(eligible.UNDERLYING_SYMBOL)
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
    out["member"] = (out.symbol.isin(universe) & out.exchange.eq("NSE")) if universe else None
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


def load_facts(contents):
    if not contents:
        return {}
    if len(contents) > 4_000_000:
        raise ValueError("The supplement must be under 4 MB.")
    df = pd.read_csv(BytesIO(contents), dtype=str, keep_default_na=False)
    if not {"ticker","session"}.issubset(df) or set(df.columns)-set(["ticker","session",*FACTS]):
        raise ValueError("Use the supplied column names, including ticker and session.")
    result = {}
    for item in df.to_dict("records"):
        key = (item["ticker"].strip().upper(), date.fromisoformat(item["session"].strip()).isoformat())
        if not re.fullmatch(r"[A-Z0-9&.\-]+\.(NS|BO)", key[0]) or key in result:
            raise ValueError("Use a single row per Yahoo ticker and date.")
        numbers = {}
        for k in FACTS:
            raw = item.get(k, "").strip()
            if raw:
                v = float(raw)
                if (not np.isfinite(v) or (k.startswith("fii") and not 0 <= v <= 100)
                        or (k in ("close_15m","market_cap_cr") and v <= 0)):
                    raise ValueError("Invalid number in " + k)
                numbers[k] = v
        result[key] = numbers
    return result


@st.cache_data(ttl=1800, max_entries=100, show_spinner=False)
def daily(ticker, cutoff):
    import yfinance as yf
    frame = yf.Ticker(ticker).history(period="5y", interval="1d", auto_adjust=False,
                                      actions=False, timeout=10)
    if frame is None or frame.empty:
        raise ValueError("Empty price history")
    return frame


@st.cache_data(ttl=1800, max_entries=200, show_spinner=False)
def final_bar(ticker, day):
    import yfinance as yf
    rows = yf.Ticker(ticker).history(period="5d", interval="15m", auto_adjust=False,
                                    actions=False, timeout=8)
    if rows is None or rows.empty or rows.index.tz is None:
        return None
    ix = rows.index.tz_convert("Asia/Kolkata")
    closes = rows.Close[(ix.date == day) & (ix.hour == 15) & (ix.minute == 15)]
    if len(closes) == 1 and np.isfinite(closes.iloc[0]) and closes.iloc[0] > 0:
        return float(closes.iloc[0])
    return None


@st.cache_data(ttl=1800, max_entries=200, show_spinner=False)
def cap_snapshot(ticker, day):
    import yfinance as yf
    info = yf.Ticker(ticker).fast_info
    if info["currency"] == "INR":
        value = info["marketCap"]
        if value and np.isfinite(value) and value > 0:
            return float(value)/10_000_000
    return None


def check(item, today, cutoff, min_price, min_volume, facts, enabled, clean, indicators,
          reader=daily, supplement=True, recorder=None):
    row = dict(item, session="", days=0, close=None, status="No price history",
               count=0, evaluated=0, matched_screeners="", detail="", sources="")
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
        extra = dict(facts.get((item["ticker"],day.isoformat()),{}))
        sources = ["Dated CSV"] if extra else []
        values = rules(bars,item["member"],extra)
        needed = [values[k] for k in enabled]
        # Only spend an extra data request when daily conditions already passed.
        if supplement:
            for label, field, fetch, source in [
                ("15m","close_15m",final_bar,"Yahoo 15:15 IST candle"),
                ("cap","market_cap_cr",cap_snapshot,"Yahoo current market cap")]:
                if field not in extra and any(label in status for status in needed):
                    try:
                        value = fetch(item["ticker"], day)
                    except Exception:
                        value = None
                    if value is not None:
                        extra[field] = value
                        sources.append(source)
            values = rules(bars,item["member"],extra)
        row["sources"] = ", ".join(sources)
        for field in extra:
            row[field] = extra[field]
        row.update({k:values[k] for k in enabled})
        row["status"] = "Checked"
    except Exception as exc:
        row["status"] = "Unavailable · " + type(exc).__name__
    return row


def rank(rows, enabled):
    out = pd.DataFrame(rows)
    if out.empty:
        return out, out
    newest = max(out.session)
    checked = out.status.eq("Checked")
    old = checked & out.session.ne(newest)
    out.loc[old,"status"] = "Behind latest session"
    for name in enabled:
        if name not in out:
            out[name] = "—"
        out.loc[~out.status.eq("Checked"),name] = "—"
    out["count"] = out[enabled].eq(YES).sum(axis=1)
    out["evaluated"] = out[enabled].isin([YES,NO]).sum(axis=1)
    out["matched_screeners"] = out[enabled].apply(
        lambda r:", ".join(k for k in enabled if r[k]==YES), axis=1)
    out.loc[out.status.eq("Checked") & out["evaluated"].lt(len(enabled)),"status"] = "Some inputs missing"
    out.loc[out.status.eq("Checked") & out["count"].eq(0),"status"] = "No rule matched"
    out.loc[out.status.eq("Checked") & out["count"].gt(0),"status"] = "Matched"
    out = out.sort_values(["count","evaluated","ticker"],ascending=[False,False,True])
    # Keep the strongest single listing. Never pool rules across exchanges.
    positive = out[out["count"] > 0].copy()
    positive["nse"] = positive.exchange.eq("NSE")
    positive = positive.sort_values(["count","evaluated","nse","ticker"],
                                    ascending=[False,False,False,True])
    return out, positive.drop_duplicates("isin").drop(columns="nse")
