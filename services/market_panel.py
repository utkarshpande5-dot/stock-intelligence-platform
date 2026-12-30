"""Coverage diagnostics for legacy reports only."""
import pandas as pd


def _coverage(audit,checked,enabled,price,volume):
    """Exclusive pre-screen reasons. One screened listing may lack several inputs."""
    excluded=audit.loc[~checked].copy()
    reason=excluded.status.copy()
    missing=excluded.session.fillna("").eq("")
    reason.loc[missing]="No session returned"
    filtered=excluded.status.eq("Below price or volume filter")
    if filtered.any() and {"close","avg_volume"}.issubset(excluded):
        low=excluded.close.lt(price)
        thin=excluded.avg_volume.lt(volume)
        reason.loc[filtered & low & thin]="Below price and volume minimums"
        reason.loc[filtered & low & ~thin]="Below minimum price"
        reason.loc[filtered & ~low & thin]="Below minimum volume"
    rows=[]
    def add(group, label, items):
        rows.append({"Group":group,"Reason":label,"Total":len(items),
                     "NSE":int(items.exchange.eq("NSE").sum()),"BSE":int(items.exchange.eq("BSE").sum())})
    add("Overview","Attempted",audit)
    add("Overview","Excluded",excluded)
    add("Overview","Screened",audit.loc[checked])
    add("Overview","All rules resolved",audit.loc[checked & audit.evaluated.eq(len(enabled))])
    add("Overview","Incomplete",audit.loc[checked & audit.evaluated.lt(len(enabled))])
    for label,items in excluded.groupby(reason):
        add("Exclusions",label,items)
    for name in enabled:
        unknown=checked & ~audit[name].isin(["Match","No"])
        for label,items in audit.loc[unknown].groupby(name,dropna=False):
            add("Inputs",f"{name} · {label}",items)
    return pd.DataFrame(rows)
