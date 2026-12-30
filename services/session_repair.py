"""Official, venue-specific daily files for missing special sessions. Never interpolate a price."""
import csv
from collections import Counter
from datetime import date, timedelta
from io import BytesIO, StringIO
from math import isfinite
from zipfile import ZipFile
import re

import pandas as pd
import requests

SPECIAL = {'2026-02-01': '2026-01-30', '2026-11-08': '2026-11-06'}
VENUES = ('NSE', 'BSE')
MAX_FILE = 8_000_000


def file_url(venue, day):
    stamp = date.fromisoformat(day).strftime('%Y%m%d')
    if venue == 'NSE':
        return 'https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_'+stamp+'_F_0000.csv.zip'
    if venue == 'BSE':
        return 'https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_'+stamp+'_F_0000.CSV'
    raise ValueError('Unknown venue')


def download(url):
    with requests.get(url, headers={'User-Agent':'Mozilla/5.0'}, timeout=(5, 20), stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise OSError('Official file unavailable')
        raw = bytearray()
        for chunk in response.iter_content(131072):
            raw.extend(chunk)
            if len(raw) > MAX_FILE:
                raise ValueError('Oversized archive')
        return bytes(raw)


def read_close(raw, venue, day, allowed_series=None):
    if len(raw) > MAX_FILE:
        raise ValueError('Oversized file')
    if raw[:2] == b'PK':
        with ZipFile(BytesIO(raw)) as z:
            members = [p for p in z.infolist() if p.filename.lower().endswith('.csv')]
            if len(members) != 1 or members[0].file_size > MAX_FILE:
                raise ValueError('Unexpected archive')
            raw = z.read(members[0])
    data, seen = {}, set()
    for row in csv.DictReader(StringIO(raw.decode('utf-8-sig'))):
        if (row['TradDt'],row['Src'],row['Sgmt']) != (day, venue, 'CM'):
            raise ValueError('Mismatched venue or date')
        if allowed_series is not None and row.get('SctySrs') not in allowed_series:
            continue
        key = row['ISIN']
        if not re.fullmatch(r'INE[A-Z0-9]{4}01[A-Z0-9]{3}',key or ''):
            continue
        if key in seen:
            data.pop(key, None)
            continue
        seen.add(key)
        if row['FinInstrmTp']!='STK' or row['SsnId']!='F1':
            continue
        try:
            o,h,l,c,v,prev = [float(row[k]) for k in
                  ('OpnPric','HghPric','LwPric','ClsPric','TtlTradgVol','PrvsClsgPric')]
        except (ValueError,TypeError):
            continue
        if not (all(isfinite(x) and x>0 for x in (o,h,l,c,v,prev)) and l<=o<=h and l<=c<=h and v.is_integer()):
            continue
        data[key] = (row['TckrSymb'],row['FinInstrmId'],prev,
                     dict(Open=o,High=h,Low=l,Close=c,Volume=int(v)))
    if not data:
        raise ValueError('Empty cash file')
    return data


def expected(cutoff, feed=None):
    # Also recognise future weekend sessions actually recorded in the EOD calendar.
    low = str(cutoff - timedelta(days=815))
    dates = dict(SPECIAL)
    if feed:
        for prev, day in zip(feed.days,feed.days[1:]):
            if date.fromisoformat(day).weekday() >= 5:
                dates.setdefault(day,prev)
    return {k:v for k,v in sorted(dates.items()) if low <= k < str(cutoff)}


class Repair:
    def __init__(self, cutoff, feed=None, reader=download):
        self.stats, self.data, self.errors = {}, {}, 0
        self.dates = expected(cutoff,feed)
        for venue in VENUES:
            for day, prior in self.dates.items():
                key = (venue,day)
                counter = self.stats[key] = Counter()
                try:
                    self.data[key] = read_close(reader(file_url(venue,day)),venue,day)
                    counter['records'] = len(self.data[key])
                except Exception:
                    counter['unavailable'] = 1

    def apply(self, item, bars):
        if bars.empty or 'Open' not in bars:
            return bars
        fills = {}
        for day, prior in self.dates.items():
            key = (item['exchange'],day)
            log = self.stats[key]
            mark = pd.Timestamp(day)
            if not bars.index[0]<mark<bars.index[-1]:
                continue
            if mark in bars.index:
                log['present'] += 1
                continue
            tick = self.data.get(key,{}).get(item['isin'])
            if tick is None:
                log['unmatched'] += 1
                continue
            symbol,code,prev,bar = tick
            if (item['exchange']=='BSE' and str(item.get('code',''))!=code or
                    item['exchange']=='NSE' and symbol!=item['symbol']):
                log['identity'] += 1
                continue
            # Quotes from a different split basis cannot be spliced together.
            i = bars.index.searchsorted(mark)
            if (bars.index[i-1] != pd.Timestamp(prior) or
                    abs(float(bars.Close.iat[i-1])-prev) > max(0.011,prev*0.00002)):
                log['basis'] += 1
                continue
            fills[mark] = bar
        if not fills:
            return bars
        insert = pd.DataFrame.from_dict(fills,orient='index').reindex(columns=bars.columns)
        for field in ('Stock Splits','Dividends'):
            if field in insert:
                insert[field] = 0.
        out = pd.concat([bars,insert]).sort_index()
        if not out.index.is_unique:
            raise ValueError('Duplicate dates')
        for mark in fills:
            self.stats[item['exchange'],str(mark.date())]['restored'] += 1
        return out

    def summary(self):
        return [dict(venue=v, day=d, url=file_url(v,d), **counts)
                for (v,d),counts in self.stats.items()]
