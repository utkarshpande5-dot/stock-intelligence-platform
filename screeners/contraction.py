def check(df):
    # Price range contraction proxy; replace with true multi-week range/ATR logic
    width=(df["high_20"]-df["low_20"])/df["close"]
    return (width < 0.10) & (df["close"] > df["ema50"])
