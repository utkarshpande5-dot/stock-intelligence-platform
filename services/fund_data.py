"""Use the published MFPRO composition file. We do not download individual AMC workbooks."""
from datetime import date, timedelta
from io import BytesIO
from hashlib import sha256
import pandas as pd
import numpy as np
import requests

URL='https://api.tigzig.com/downloads/mf_portfolio_holdings.csv'
PANEL={
    'Axis':'AXISFOCUSED AXISMCF AXISSMALLCAP',
    'Franklin':'FRANKLINFOCUSED',
    'HDFC':'HDFCFLEXICAP HDFCFOCUSED HDFCLARGECAP HDFCMIDCAP HDFCSMALLCAP',
    'ICICI Prudential':'ICICIFOCUSED ICICILARGECAP ICICIVALUE',
    'Kotak':'KOTAKFLEXICAP KOTAKMIDCAP',
    'Mirae Asset':'MIRAELARGECAP',
    'Motilal Oswal':'MOTILALMIDCAP',
    'Nippon India':'NIPPONLARGECAP NIPPONMIDCAP NIPPONSMALLCAP',
    'PPFAS':'PPFASFLEXICAP',
    'SBI':'SBICONTRA SBIFOCUSED SBILARGECAP SBISMALLCAP',
}
HOUSE={code:amc for amc,codes in PANEL.items() for code in codes.split()}
COLUMNS='fund_code fund_name month_end isin isin_as_filed asset_group asset_subgroup quantity pct_of_fund'.split()
DELAY=20

def previous(day):
    return day.replace(day=1)-timedelta(days=1)

def vintage(day,delay=DELAY):
    # Latest month-end at least 20 calendar days old. Never reach back on a stale feed.
    limit=day-timedelta(days=delay)
    return previous(limit+timedelta(days=1))

def fetch():
    raw=bytearray()
    with requests.get(URL,stream=True,timeout=(5,25)) as r:
        r.raise_for_status()
        for block in r.iter_content(131072):
            raw.extend(block)
            if len(raw)>24_000_000:
                raise ValueError('Unexpectedly large monthly file')
    return parse(bytes(raw))

def changes(old,now):
    """Treat each AMC as a single voter. Comparable existing positions only."""
    pair=now.join(old,how='outer',lsuffix='_new',rsuffix='_old').fillna(0)
    pair['delta']=pair.w_new-pair.w_old
    active=pair.q_old.gt(0)
    pair['up']=active & (pair.q_new>=1.05*pair.q_old-1e-7) & (pair.delta>=.05-1e-9)
    pair['down']=active & (pair.q_new<=.95*pair.q_old+1e-7) & (pair.delta<=-.05+1e-9)
    up=pair.up.groupby('isin').sum()
    down=pair.down.groupby('isin').sum()
    selected=up[(up>=2)&(up>down)].index
    out={}
    for isin in sorted(selected):
        grp=pair.xs(isin,level='isin')
        # A remapped ISIN, placeholder or duplicate can distort the quantity comparison.
        if grp.bad_new.any() or grp.bad_old.any():
            continue
        details=[]
        for name,x in grp.sort_index().iterrows():
            details.append(dict(house=name,prior=int(x.q_old),shares=int(x.q_new),
                            weight=round(float(x.w_new),5),change=round(float(x.delta),5),
                            vote='Added' if x.up else 'Trimmed' if x.down else 'No vote'))
        out[isin]=dict(added=int(up[isin]),trimmed=int(down[isin]),detail=details)
    return out

def parse(raw):
    df=pd.read_csv(BytesIO(raw),usecols=COLUMNS,dtype=str,keep_default_na=False)
    df=df[df.fund_code.isin(HOUSE)].copy()
    df['house']=df.fund_code.map(HOUSE)
    df['w']=pd.to_numeric(df.pct_of_fund,errors='coerce')
    months={}
    rejected=[]
    for key,g in df.groupby('month_end',sort=True):
        end=date.fromisoformat(key)
        totals=g.groupby('fund_code').w.sum()
        if (end!=previous(end+timedelta(days=1)) or set(totals.index)!=set(HOUSE)
                or not np.isfinite(g.w).all() or not totals.between(99,101).all()):
            rejected.append(key)
            continue
        p=g[(g.asset_group=='Equity') & (g.asset_subgroup=='Listed shares')].copy()
        p['q']=pd.to_numeric(p.quantity,errors='coerce')
        if (set(p.fund_code)!=set(HOUSE) or not np.isfinite(p.q).all() or (p.q<=0).any()
                or (p.q%1!=0).any() or not p['isin'].str.fullmatch('INE[A-Z0-9]{9}').all()
                or not p.w.between(0,100).all()):
            rejected.append(key)
            continue
        p['bad']=((p['isin']!=p.isin_as_filed)|p.duplicated(['fund_code','isin'],False)).astype(int)
        # Equal scheme weights inside each AMC, including zero positions.
        p['w']=p.w/p.house.map({k:len(v.split()) for k,v in PANEL.items()})
        months[end]=p.groupby(['house','isin'])[['q','w','bad']].sum()
    if not months:
        raise ValueError('No complete fund month')
    pairs={d:changes(months[previous(d)],months[d]) for d in sorted(months) if previous(d) in months}
    return dict(pairs=pairs,rejected=rejected,months=len(months),latest=str(max(months)),
                fingerprint=sha256(raw).hexdigest()[:12])
