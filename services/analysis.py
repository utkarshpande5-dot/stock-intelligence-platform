def build_trade_plan(row):
    entry=float(row["close"])
    atr=max(float(row.get("atr",entry*0.02)),entry*0.005)
    stop=max(0.01,entry-1.5*atr)
    risk=entry-stop
    return {"entry":entry,"stop":stop,"target1":entry+2*risk,"target2":entry+3*risk,"risk":risk}
