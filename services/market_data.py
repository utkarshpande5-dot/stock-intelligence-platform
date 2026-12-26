import pandas as pd
import numpy as np
from pathlib import Path

def demo_data():
    names = [
        ("RELIANCE","Reliance Industries","NSE"),("TCS","Tata Consultancy Services","NSE"),
        ("INFY","Infosys","NSE"),("HDFCBANK","HDFC Bank","NSE"),("ICICIBANK","ICICI Bank","NSE"),
        ("LT","Larsen & Toubro","NSE"),("BEL","Bharat Electronics","NSE"),("TRENT","Trent","NSE"),
        ("HAL","Hindustan Aeronautics","NSE"),("CAMS","Computer Age Management Services","NSE"),
        ("500325","Reliance Industries","BSE"),("532454","Bharti Airtel","BSE"),
    ]
    rng = np.random.default_rng(19)
    rows=[]
    for sym,name,ex in names:
        close=float(rng.uniform(180,3200))
        prev=close*(1+rng.normal(0,0.018))
        rows.append(dict(symbol=sym,name=name,exchange=ex,close=close,prev_close=prev,
                         change_pct=(close/prev-1)*100,avg_volume=int(rng.integers(60000,900000)),
                         high_20=close*rng.uniform(1.01,1.13),low_20=close*rng.uniform(.88,.99),
                         ema20=close*rng.uniform(.96,1.02),ema50=close*rng.uniform(.92,1.04),
                         ema200=close*rng.uniform(.85,1.08),atr=close*rng.uniform(.012,.035)))
    return pd.DataFrame(rows)

def load_market_data(mode, exchanges):
    if mode.startswith("Demo"):
        df=demo_data()
    else:
        path=Path("data/universe.csv")
        if not path.exists():
            stubs = demo_data()
            return stubs[stubs.exchange.isin(exchanges)]
        universe=pd.read_csv(path)
        rows=[]
        try:
            import yfinance as yf
            for _,r in universe.iterrows():
                if r["exchange"] not in exchanges: continue
                suffix=".NS" if r["exchange"]=="NSE" else ".BO"
                hist=yf.download(str(r["symbol"])+suffix, period="1y", interval="1d", progress=False, auto_adjust=True)
                if hist.empty: continue
                close_series=hist["Close"].dropna()
                vol_series=hist["Volume"].dropna()
                close=float(close_series.iloc[-1]); prev=float(close_series.iloc[-2]) if len(close_series)>1 else close
                returns=close_series.pct_change().dropna()
                rows.append(dict(symbol=str(r["symbol"]),name=str(r["name"]),exchange=r["exchange"],
                    close=close,prev_close=prev,change_pct=(close/prev-1)*100,
                    avg_volume=float(vol_series.tail(20).mean()) if len(vol_series) else 0,
                    high_20=float(hist["High"].tail(20).max()),low_20=float(hist["Low"].tail(20).min()),
                    ema20=float(close_series.ewm(span=20).mean().iloc[-1]),
                    ema50=float(close_series.ewm(span=50).mean().iloc[-1]),
                    ema200=float(close_series.ewm(span=200).mean().iloc[-1]),
                    atr=float((hist["High"]-hist["Low"]).tail(14).mean())))
            df=pd.DataFrame(rows)
        except Exception:
            return pd.DataFrame()
    return df[df.exchange.isin(exchanges)].copy()
