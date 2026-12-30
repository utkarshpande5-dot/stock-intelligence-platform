"""Day-specific public inputs only. No holdings or passwords leave the runner."""

from datetime import date, datetime, timedelta
from pathlib import Path
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile
import json, math, re, time
import requests
import pandas as pd
from services.portfolio import following

ROOT = Path(__file__).resolve().parents[1]
CUTOFF = date(2026, 12, 29)
BASE = "https://nsearchives.nseindia.com/content/"
NSE = "https://www.nseindia.com"
INDICES = "https://www.niftyindices.com"
RAW = "https://raw.githubusercontent.com/kaushikghoshindia/NSE500Tracker/12c39e801040e41e0ef2001f8027f4468e7fa697/data/indices/nifty%2050.csv"
ARCHIVE = "https://huggingface.co/datasets/tejhq/indian-markets/resolve/48bd739ac22fc2f22381652dc7e913d3e5f257df/"
NAMES = "date symbol isin series open high low close volume".split()
FIELDS = (
    "TradDt TckrSymb ISIN SctySrs OpnPric HghPric LwPric ClsPric TtlTradgVol".split()
)


def retry(fn):
    for n in range(3):
        try:
            return fn()
        except Exception:
            if n == 2:
                raise
            time.sleep(2 ** (n + 1))


def index_values(rows, total):
    if isinstance(rows, dict):
        rows = rows["d"]
    if isinstance(rows, str):
        rows = json.loads(rows)
    out = {}
    for r in rows:
        title = r["Index Name" if total else "INDEX_NAME"].strip().upper()
        if title != ("NIFTY 500" if total else "NIFTY 50"):
            continue
        d = datetime.strptime(
            r["Date" if total else "HistoricalDate"], "%d %b %Y"
        ).date()
        value = float(
            str(r["TotalReturnsIndex" if total else "CLOSE"]).replace(",", "")
        )
        if not math.isfinite(value) or value <= 0 or (d in out and out[d] != value):
            raise ValueError("Index data")
        out[d] = value
    return out


def action(subject):
    text = subject.lower()
    a = dict(factor=1.0, dividend=0.0, blocked=False, review=False)
    if "bonus" in text:
        m = re.search(r"bonus[^0-9]{0,25}(\d+)\s*:\s*(\d+)", text)
        if m and int(m[2]):
            a["factor"] *= 1 + int(m[1]) / int(m[2])
        else:
            a["review"] = True
    if "split" in text or "sub-division" in text or "consolidation" in text:
        m = re.search(
            r"from\s*(?:rs|re|₹)?[.\s]*([\d.]+).*?\bto\s*(?:rs|re|₹)?[.\s]*([\d.]+)",
            text,
        )
        if m and float(m[2]):
            a["factor"] *= float(m[1]) / float(m[2])
        else:
            a["review"] = True
    if "dividend" in text:
        amt = re.findall(r"(?:\brs\.?|\bre\.?|₹)\s*(\d+(?:\.\d+)?)", text)
        if len(amt) == 1:
            a["dividend"] = float(amt[0])
        else:
            a["review"] = True
    if re.search(
        r"rights|merger|scheme of arrangement|amalgamation|spin.off|restructur|capital reduction",
        text,
    ):
        a["review"] = True
    a["blocked"] = a["review"] or a["factor"] <= 0
    return a


def parse_actions(entries, start, end):
    events = {}
    seen = set()
    kinds = {}
    if not isinstance(entries, list):
        raise ValueError("Action feed")
    for e in entries:
        key = str(e["isin"])[:9]
        if not key.startswith("INE") or e["series"].strip() not in ("EQ", "BE", "BZ"):
            continue
        day = datetime.strptime(e["exDate"], "%d-%b-%Y").date()
        tag = (key, day, e["subject"].strip().lower())
        if tag in seen or not start <= day <= end:
            continue
        seen.add(tag)
        a = action(e["subject"])
        if a["factor"] == 1 and not a["dividend"] and not a["review"]:
            continue
        by_key = events.setdefault(day, {})
        kind = (
            "bonus" if "bonus" in tag[2] else "split" if a["factor"] != 1 else "other"
        )
        if key in by_key:
            prev = by_key[key]
            if {kind, kinds[day, key]} == {"split", "bonus"} and not (
                a["review"] or prev["review"]
            ):
                a["factor"] *= prev["factor"]
                kind = "combined"
            else:
                a.update(review=True, blocked=True)
        kinds[day, key] = kind
        by_key[key] = a
    return events


def cash_frame(df):
    df = df.loc[
        df["isin"].str.fullmatch(r"INE[A-Z0-9]{4}01[A-Z0-9]{3}", na=False)
        & df.series.isin(["EQ", "BE", "BZ"])
    ].copy()
    df["date"] = pd.to_datetime(df.date)
    df["key"] = df["isin"].str[:9]
    df = df.drop_duplicates(["date", "key"], keep=False)
    return df.loc[(df.close > 0) & (df.high >= df.low) & (df.volume >= 0)]


def bhav(data, d):
    f = cash_frame(
        pd.read_csv(BytesIO(data), usecols=FIELDS).rename(
            columns=dict(zip(FIELDS, NAMES))
        )
    )
    if len(f) < 1000 or not f.date.eq(pd.Timestamp(d)).all():
        raise ValueError("Incomplete session")
    return f


class Feed:
    def __init__(self, cache):
        self.cache = Path(cache)
        self.http = requests.Session()
        self.http.headers.update(
            {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-IN,en;q=0.8"}
        )

    def get(self, url):
        res = self.http.get(url, timeout=(12, 75))
        res.raise_for_status()
        return res.content

    def file(self, name, digest=None):
        path = self.cache / name
        if path.exists():
            data = path.read_bytes()
            if not digest or sha256(data).hexdigest() == digest:
                return data

        def load():
            if name.endswith(".txt"):
                stamp = path.stem[3:]
                with ZipFile(
                    BytesIO(
                        self.get(
                            BASE + f"cm/BhavCopy_NSE_CM_0_0_0_{stamp}_F_0000.csv.zip"
                        )
                    )
                ) as z:
                    (item,) = [
                        p for p in z.infolist() if p.filename.lower().endswith(".csv")
                    ]
                    if item.file_size > 10_000_000:
                        raise ValueError("Unexpected archive")
                    data = z.read(item)
                bhav(data, datetime.strptime(stamp, "%Y%m%d").date())
            elif name == "nifty.csv":
                data = self.get(RAW)
            else:
                yr = path.stem[-4:]
                folder = "actions" if "events_" in name else f"nse/year%3D{yr}"
                data = self.get(ARCHIVE + folder + f"/nse_{yr}.parquet")
            if digest and sha256(data).hexdigest() != digest:
                raise ValueError("Seed changed")
            return data

        data = retry(load)
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        return data

    def actions(self, d):
        url = NSE + "/api/corporates-corporateActions?index=equities"
        result = {}
        start = date(2026, 10, 31)
        try:
            self.http.get(
                NSE + "/companies-listing/corporate-filings-actions", timeout=10
            )
        except requests.RequestException:
            pass
        while start <= d:
            end = min(d, start + timedelta(days=89))
            link = url + f"&from_date={start:%d-%m-%Y}&to_date={end:%d-%m-%Y}"

            def read():
                rows = json.loads(self.get(link))
                if not rows and (end - start).days >= 7:
                    raise ValueError("Missing corporate actions")
                return parse_actions(rows, start, end)

            result.update(retry(read))
            start = end + timedelta(days=1)
        return result

    def series(self, start, end, total):
        target = "NIFTY 500" if total else "NIFTY 50"
        method = (
            "getTotalReturnIndexString" if total else "getHistoricaldatatabletoString"
        )
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Referer": INDICES + "/reports/historical-data",
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        }
        data = {
            "cinfo": "{'name':'%s','startDate':'%s','endDate':'%s','indexName':'%s'}"
            % (target, start.strftime("%d-%b-%Y"), end.strftime("%d-%b-%Y"), target)
        }
        r = self.http.post(
            INDICES + "/Backpage/" + method,
            json=data,
            headers=headers,
            timeout=(10, 35),
        )
        r.raise_for_status()
        return index_values(r.json(), total)

    def nifty_close(self, d):
        try:
            csv = self.get(BASE + f"indices/ind_close_all_{d:%d%m%Y}.csv")
            f = pd.read_csv(BytesIO(csv))
            (value,) = f.loc[
                f["Index Name"].eq("Nifty 50")
                & f["Index Date"].eq(d.strftime("%d-%m-%Y")),
                "Closing Index Value",
            ]
            return float(value)
        except Exception:
            data = json.loads(self.get(NSE + "/api/allIndices"))
            stamp = datetime.strptime(data["timestamp"], "%d-%b-%Y %H:%M")
            if (
                stamp.date() != d
                or (stamp.hour, stamp.minute) < (15, 40)
                or d == date(2027, 10, 29)
            ):
                raise ValueError("Missing official close")
            (row,) = [x for x in data["data"] if x["index"] == "NIFTY 50"]
            return float(row["last"])

    def collect(self, d):
        frames = []
        seed_events = []
        for line in (ROOT / "seed.sha256").read_text().splitlines():
            digest, name = line.split()
            data = self.file(name, digest)
            if name == "nifty.csv":
                f = pd.read_csv(BytesIO(data), parse_dates=["Date"])
                prices = dict(zip(f.Date.dt.date, f.Close))
            elif name.endswith(".txt"):
                frames.append(
                    bhav(data, datetime.strptime(Path(name).stem[3:], "%Y%m%d").date())
                )
            elif "events_" in name:
                seed_events.append(pd.read_parquet(BytesIO(data)))
            else:
                frames.append(cash_frame(pd.read_parquet(BytesIO(data), columns=NAMES)))
        day = following(CUTOFF)
        extra = []
        while day <= d:
            frames.append(bhav(self.file(f"history/extra/NSE{day:%Y%m%d}.txt"), day))
            extra.append(day)
            day = following(day)
        if extra:
            try:
                prices.update(self.series(CUTOFF, d, False))
            except Exception:
                pass
            for day in extra:
                if day not in prices:
                    prices[day] = retry(lambda: self.nifty_close(day))
        history = pd.concat(frames, ignore_index=True)
        dates = pd.DatetimeIndex(sorted(history.date.unique()))
        if (
            dates[-1].date() != d
            or not {date(2026, 2, 1), date(2026, 11, 8)}.issubset(set(dates.date))
            or history.groupby("date").size().min() < 1000
        ):
            raise ValueError("Calendar mismatch")
        levels = [float(prices[x]) for x in dates.date[-200:]]
        if len(levels) != 200 or not all(math.isfinite(x) and x > 0 for x in levels):
            raise ValueError("Nifty history")
        return (
            history,
            pd.concat(seed_events),
            self.actions(d),
            (levels[-1], sum(levels[-50:]) / 50, sum(levels) / 200),
        )
