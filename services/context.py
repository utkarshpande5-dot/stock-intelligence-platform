"""Current universe context. No present-day sector labels are used to fit a backtest."""
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
import re
import numpy as np
import pandas as pd
import requests

MIN_BREADTH = 30
MIN_PEERS = 5
HOURS = [555,615,675,735,795,855]  # 09:15 to 14:15, excluding the short 15:15 stub
CSV_ROOT = "https://archives.nseindia.com/content/indices/"


def industry_map(content):
    df=pd.read_csv(BytesIO(content),dtype=str,keep_default_na=False)
    df.columns=df.columns.str.strip()
    out={}
    for code,label in zip(df["ISIN Code"],df["Industry"]):
        key=code.strip().upper()
        label=" ".join(label.split())
        if re.fullmatch(r"INE[A-Z0-9]{9}",key) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 &'().,/-]{0,80}",label):
            out[key]=label
    return out


def sectors():
    mapping={}
    sources=[]
    for filename,name in [('ind_nifty500list.csv','Nifty 500'),('ind_niftymicrocap250_list.csv','Microcap 250')]:
        try:
            r=requests.get(CSV_ROOT+filename,timeout=(4,10))
            r.raise_for_status()
            chunk=industry_map(r.content)
            if chunk:
                mapping.update(chunk)
                sources.append(name)
        except (ValueError,KeyError,requests.RequestException,OSError):
            pass
    path=Path(__file__).resolve().parent.parent/'data'/'sector_map.csv'
    if path.is_file():
        try:
            manual=industry_map(path.read_bytes())
            if manual:
                mapping.update(manual)
                sources.append('Local overrides')
        except (ValueError,KeyError,OSError):
            sources.append('Overrides unreadable')
    return mapping,sources


def direction(a,b):
    if not np.isfinite(a) or not np.isfinite(b):
        return 'Unknown'
    if a>0 and b>0:
        return 'Bullish'
    if a<0 and b<0:
        return 'Bearish'
    return 'Sideways'


def features(bars):
    c,h,l,v=[bars[k].astype(float) for k in ['Close','High','Low','Volume']]
    ema20=c.ewm(span=20,adjust=False).mean()
    ema50=c.ewm(span=50,adjust=False).mean()
    # Friday labels stay in the future until a week is complete.
    week=c.resample('W-FRI').last().dropna()
    average=week.ewm(span=10,adjust=False,min_periods=10).mean()
    w=pd.DataFrame({'week_gap':100*(week/average-1),'week_slope':100*(average/average.shift()-1)})
    w=w.reindex(c.index,method='ffill',tolerance=pd.Timedelta(days=9))
    flow=((2*c-l-h)/(h-l).replace(0,np.nan)).fillna(0)*v
    w['flow']=flow.rolling(20).sum()/v.rolling(20).sum()
    w['day_gap']=100*(c/ema20-1)
    w['day_spread']=100*(ema20/ema50-1)
    w['one_day']=100*(c/c.shift(1)-1)
    return w


def snapshot(item,bars,m):
    r=m.iloc[-1]
    if not np.isfinite([r.change20,r.flow,r.volume_ratio,r.trend,r.slow]).all():
        return None
    return dict(ticker=item['ticker'],isin=item['isin'],day=bars.index[-1].date().isoformat(),
                above50=bool(r.trend>0),above200=bool(bars.Close.iloc[-1]>r.slow),
                ret=round(float(r.change20),4),volume=round(float(r.volume_ratio),3),
                flow=round(float(r.flow),4),weekly=direction(r.week_gap,r.week_slope),
                daily=direction(r.day_gap,r.day_spread))


def market(rows,session,source=None,limited=False):
    mapping,origin=source or ({},[])
    listings=[dict(x) for x in rows if x and x['day']==session]
    # Prefer NSE for identical securities for cross-sectional statistics.
    primary={}
    for x in listings:
        x['sector']=mapping.get(x['isin'],'Unmapped')
        if x['isin'] not in primary or x['ticker'].endswith('.NS'):
            primary[x['isin']]=x
    unique=list(primary.values())
    n=len(unique)
    out=dict(session=session,sources=origin,count=n,mapped=sum(x['sector']!='Unmapped' for x in unique),
             median=None,above50=None,above200=None,regime='Unavailable',sectors=[],stocks=listings)
    if n:
        out['median']=round(float(np.median([x['ret'] for x in unique])),3)
        for field in ['above50','above200']:
            out[field]=round(100*sum(x[field] for x in unique)/n,2)
    if n>=MIN_BREADTH and not limited:
        out['regime']='Sideways'
        if min(out['above50'],out['above200'])>=60 and out['median']>0:
            out['regime']='Bullish'
        if max(out['above50'],out['above200'])<=40 and out['median']<0:
            out['regime']='Bearish'
    else:
        out['notice']='Insufficient breadth or incomplete scan. Sector returns are descriptive only.'
    groups={}
    for x in unique:
        if x['sector']!='Unmapped':
            groups.setdefault(x['sector'],[]).append(x['ret'])
    for label,values in groups.items():
        med=round(float(np.median(values)),3)
        out['sectors'].append(dict(sector=label,count=len(values),median=med,
                              edge=round(med-out['median'],3) if len(values)>=MIN_PEERS else None))
    out['sectors'].sort(key=lambda x:(x['edge'] is None,-(x['edge'] or 0),x['sector']))
    return out


def hourly(frame,session):
    """Reject stale, incomplete, duplicate or ambiguous intraday observations."""
    out=dict(direction='Unknown',reason='Hourly history missing or timezone unavailable.')
    if frame is None or frame.empty or frame.index.tz is None or 'Close' not in frame:
        return out
    close=pd.to_numeric(frame.Close,errors='coerce')
    close.index=frame.index.tz_convert('Asia/Kolkata')
    day=date.fromisoformat(session)
    keep=((close.index.date<=day)&(close.index.date>=day-timedelta(days=30))
          &((close.index.hour*60+close.index.minute).isin(HOURS)))
    close=close.loc[keep].sort_index()
    if close.index.has_duplicates or not np.isfinite(close).all() or (close<=0).any():
        return dict(direction='Unknown',reason='Invalid hourly prices or timestamps.')
    if len(close)<25 or sum(close.index.date==day)!=6:
        return dict(direction='Unknown',reason='Need all six regular hourly bars on this date and 25 recent bars.')
    ema=close.ewm(span=20,adjust=False).mean()
    return dict(direction=direction(close.iloc[-1]-ema.iloc[-1],ema.iloc[-1]-ema.iloc[-6]),
                close=round(float(close.iloc[-1]),2),ema=round(float(ema.iloc[-1]),2),
                reason='Last full hour ended at 15:15 IST on '+session+'.')


def fetch_hour(ticker,session):
    import yfinance as yf
    if not re.fullmatch(r'[A-Z0-9&.\-]+\.(NS|BO)',ticker):
        return dict(direction='Unknown',reason='Unrecognised listing.')
    try:
        end=date.fromisoformat(session)+timedelta(days=1)
        f=yf.Ticker(ticker).history(interval='60m',start=str(end-timedelta(days=31)),end=str(end),
                                     actions=False,auto_adjust=False,timeout=10)
        return hourly(f,session)
    except Exception:
        return dict(direction='Unknown',reason='Hourly data could not be verified for this date.')


def confirm_shortlists(lab,deadline,reader=fetch_hour):
    """Bound the optional intraday work and keep the main scan independent."""
    import time
    if not lab.get('market'):
        return
    market=lab['market']
    saved=market['hourly']={}
    ai=lab.get('ai',{})
    choices=[] if ai.get('checks') else ai.get('picks',[])
    # Research candidates only, always honour the AI release gate.
    queue=list(dict.fromkeys(x['ticker'] for x in [*choices,*lab.get('fixed',[])]))
    failures=0
    for ticker in queue[:12]:
        if time.monotonic()>=deadline or failures>=2:
            break
        try:
            data=reader(ticker,market['session'])
        except Exception:
            data=dict(direction='Unknown',reason='Hourly data unavailable.')
        saved[ticker]=data
        failures=failures+1 if data['direction']=='Unknown' else 0
