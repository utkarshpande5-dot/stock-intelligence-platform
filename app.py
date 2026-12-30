"""Stock Intelligence Terminal • v2.0 • cash-equity paper research."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")
PUBLICATION_BUFFER = time(16, 30)


def session_limit(now):
    return now.date() - timedelta(days=int(now.time() < PUBLICATION_BUFFER))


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


def main():
    st.set_page_config(page_title="Stock Intelligence Terminal", page_icon="📈", layout="wide")
    from services.report_view import panel, PAGES, ARCHIVE
    from services import leader_panel
    with st.sidebar:
        st.header("Stock Intelligence")
        st.caption("VERSION 2.0   ·   NSE + BSE")
        old = st.checkbox("Show previous studies", key="show_studies")
        mode = st.selectbox("Workspace", [*PAGES, *(ARCHIVE if old else ())])
        st.divider()
        st.markdown("**After close**")
        st.caption("Prices refresh after a successful scan. Friday closes set the weekly ranks.")
        st.caption("Cash equities only · Paper research · Angel One orders disabled")
    st.caption("STOCK INTELLIGENCE TERMINAL   /   2.0")
    if mode=="Portfolio tests":
        st.session_state.pop("unlocked_scan",None)
        st.session_state.pop("last_hour_check",None)
        leader_panel.tests()
    else:
        panel(None,datetime.now(IST),mode)


if __name__=="__main__":
    main()
