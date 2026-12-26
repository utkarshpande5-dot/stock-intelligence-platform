def check(df):
    # Close within 1.5% of the rolling 20-session high; prototype approximation
    return df["close"] >= df["high_20"] * 0.985
