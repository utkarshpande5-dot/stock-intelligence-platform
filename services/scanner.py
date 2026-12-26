import pandas as pd
from screeners import momentum, breakout, contraction

def run_screeners(df):
    if df is None or df.empty: return pd.DataFrame()
    checks={
        "Momentum": momentum.check(df),
        "20D breakout": breakout.check(df),
        "Trend contraction": contraction.check(df),
    }
    out=df.copy()
    out["matched_screeners"]=""
    out["match_count"]=0
    for name,mask in checks.items():
        mask=mask.reindex(out.index).fillna(False).astype(bool)
        out.loc[mask,"matched_screeners"] = out.loc[mask,"matched_screeners"].apply(lambda x: (x+", " if x else "")+name)
        out.loc[mask,"match_count"] += 1
    out["score"]=(out["match_count"]/len(checks))*60 + (out["close"]>out["ema50"]).astype(int)*15 + (out["ema50"]>out["ema200"]).astype(int)*15 + (out["change_pct"]>0).astype(int)*10
    out=out[out.match_count>0].copy()
    return out.sort_values(["score","match_count"],ascending=False)
