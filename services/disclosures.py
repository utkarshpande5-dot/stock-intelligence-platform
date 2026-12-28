"""Public NSE/BSE bulk and block archive. Unknown coverage never means a clear screen."""
from collections import defaultdict
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
import json
import re
import time
import requests

HOST='https://block.deal'
FEEDS=('NSE-BULK','NSE-BLOCK','BSE-BULK','BSE-BLOCK')
ONE=timedelta(days=1)
FOUND='Deal reported'
NONE='No deal found'
UNKNOWN='Unverified'
def iso(s):
    return date.fromisoformat(s)

def payload(url,raw):
    match=re.fullmatch(r'/assets/[a-z0-9_-]+\.([a-f0-9]{16})\.json',url,re.I)
    if not match or sha256(raw).hexdigest()[:16]!=match[1]:
        raise ValueError('Unexpected archive content')
    return json.loads(raw)

def valid_days(coverage,start,end):
    # A feed must have an affirmative successful exchange response covering the date.
    # Empty requests, unreviewed revisions and failed sessions do not establish absence.
    days={}
    excluded=set()
    for issue in coverage.get('quarantine',[]):
        for r in issue.get('retained_days',[])+issue.get('rejected',[]):
            if r.get('date'):excluded.add(r['date'][:10])
    for feed in (*FEEDS,'NSE-EOD','BSE-EOD'):
        days[feed]=set()
        for r in coverage['feeds'][feed]['windows'].values():
            if r['status']!='ok' or not r.get('receipt') or r['end']<start or r['start']>end:continue
            first,last=max(iso(r['start']),iso(start)),min(iso(r['end']),iso(end))
            if feed in FEEDS:
                if not re.search(r'\b0 rejected source rows\b',r.get('reason','')):continue
                # No same-day silence before 17:30 India time can be used as evidence.
                checked=datetime.fromisoformat(r['checked_at'].replace('Z','+00:00'))
                if checked.tzinfo is None:continue
                u=checked.astimezone(timezone.utc)
                last=min(last,u.date() if u.hour>=12 else u.date()-ONE)
            for i in range((last-first).days+1):
                days[feed].add(str(first+i*ONE))
    calendar=days['NSE-EOD']|days['BSE-EOD']
    verified=set.intersection(*days.values())-excluded
    return calendar,verified

class Deals:
    def __init__(self,days,verified,first,last,source):
        self.days=sorted(days)
        self.seq={k:i for i,k in enumerate(self.days)}
        self.ok=set(verified)
        self.first,self.last,self.source=first,last,source
        self.isins=defaultdict(dict)
        self.aliases=defaultdict(dict)
        self.loaded={}
        self.missing=[]
        self.sides=0

    def absorb(self,key,month,meta,companies):
        rows=month['rows']
        if len(rows)!=meta['count'] or not rows:
            raise ValueError('Incomplete month')
        events=set()
        bulk=defaultdict(set)
        for r in rows:
            d,ex,kind,cid=r[:4]
            if d[:7]!=key or ex+'-'+kind not in FEEDS or cid not in companies or r[5] not in ('BUY','SELL'):
                raise ValueError('Unexpected disclosure')
            if kind=='BULK':bulk[d].add(ex)
            events.add((d,ex+' '+kind.lower(),cid))
        for d,kind,cid in events:
            isin,aliases=companies[cid]
            if isin:self.isins[isin].setdefault(d,set()).add(kind)
            for token in aliases:
                self.aliases[token].setdefault(d,set()).add((isin,kind))
        # Require observable daily activity on both venues. A zero-block day can be normal.
        self.ok.difference_update([d for d in self.ok if d[:7]==key and len(bulk[d])!=2])
        self.loaded[key]=len(rows)
        self.sides+=len(rows)

    def check(self,isin,symbol,dates,code=''):
        flags=[]
        uncertain=False
        for d in dates:
            kinds=set(self.isins.get(isin,{}).get(d,()))
            for alias in (symbol,code):
                if not alias:continue
                for other,kind in self.aliases.get(alias,{}).get(d,()):
                    if other==isin:kinds.add(kind)
                    else:uncertain=True
            flags.extend(d+' '+k for k in sorted(kinds))
        # A reported event always vetoes a trade even if another report is missing.
        complete=(len(dates)==4 and all(d in self.ok and d[:7] in self.loaded for d in dates)
                  and self.seq.get(dates[-1],-1)-self.seq.get(dates[0],1)==3
                  and not uncertain)
        if flags:return FOUND,complete,' | '.join(flags)
        if complete:return NONE,True,''
        return UNKNOWN,False,'Check identity' if uncertain else 'Missing or uncertain exchange report'

def load(manifest,read,start,end):
    if manifest['columns'][:6]!=['date','exchange','kind','company','entity','side']:
        raise ValueError('Unsupported archive')
    last=min(end,manifest['meta']['latest'])
    calendar,ok=valid_days(read(manifest['coverage']),start,end)
    data=Deals(calendar,{d for d in ok if d<=last},start,last,manifest['meta']['generated_at'])
    companies={}
    for url in manifest['companies']:
        for company in read(url):
            companies[company['id']]=(company['isin'],company['aliases'])
    for k,m in sorted(manifest['months'].items(),reverse=True):
        if start[:7]<=k<=last[:7]:
            try:
                data.absorb(k,read(m['url']),m,companies)
            except (ValueError,TypeError,KeyError,IndexError,requests.RequestException,OSError):
                data.missing.append(k)
    data.ok={d for d in data.ok if d[:7] in data.loaded}
    return data

def fetch(cutoff):
    # A little over a year of daily signals. Monthly files are public JSON, no trading credentials.
    start=str(cutoff-timedelta(days=408))
    deadline=time.monotonic()+155
    with requests.Session() as session:
        def get(path):
            if time.monotonic()>deadline:raise TimeoutError()
            if path!='/data/manifest.json' and not re.fullmatch(r'/assets/[a-zA-Z0-9_.-]+\.json',path):
                raise ValueError('Bad path')
            with session.get(HOST+path,timeout=(5,18),stream=True,allow_redirects=False) as res:
                if res.status_code!=200:raise OSError('Archive unavailable')
                raw=bytearray()
                for chunk in res.iter_content(131072):
                    raw.extend(chunk)
                    if len(raw)>12000000:raise ValueError('Oversize file')
                return bytes(raw)
        def read(url):
            return payload(url,get(url))
        return load(json.loads(get('/data/manifest.json')),read,start,str(cutoff))

def codes(master):
    out={}
    for x in master[master.exchange=='BSE'].itertuples():
        out[x.isin]=str(x.code)
    return out
