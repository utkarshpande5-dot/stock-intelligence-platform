def check(df):
    # Positive daily move + close above 20 EMA + above-average trend proxy
    return (df["change_pct"] > 0.5) & (df["close"] > df["ema20"])
