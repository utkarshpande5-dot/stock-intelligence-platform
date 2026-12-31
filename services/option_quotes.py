"""Snapshot-only broker clients. No order functions or credential persistence."""

import csv
from datetime import datetime, time
from io import StringIO
from math import isfinite
from zoneinfo import ZoneInfo

import requests

from services.options import entry_price, levels, STYLES
from services.portfolio import session

IST = ZoneInfo("Asia/Kolkata")
DIRECTORIES = {
    "FYERS": "https://public.fyers.in/sym_details/NSE_FO.csv",
    "Zerodha": "https://api.kite.trade/instruments/NFO",
    "Dhan": "https://images.dhan.co/api-data/api-scrip-master-detailed.csv",
}


def directory(provider, data):
    """Match each contract on exchange ID, name, expiry, strike, side and lot."""
    result = {}
    stream = StringIO(data.decode("utf-8-sig"))
    for r in (csv.reader(stream) if provider == "FYERS" else csv.DictReader(stream)):
        if provider == "FYERS":
            # NSE_FO is headerless. Instrument type 15 is a stock option.
            if (
                len(r) < 17
                or r[2] != "15"
                or r[10:12] != ["10", "11"]
                or r[16] not in ("CE", "PE")
                or not r[9].startswith("NSE:")
            ):
                continue
            expiry = datetime.fromtimestamp(int(r[8]), IST).date().isoformat()
            key = (r[12], r[13], expiry, float(r[15]), r[16], int(r[3]))
            value = (r[9], r[0])
        elif provider == "Zerodha":
            if r["exchange"] != "NFO" or r["segment"] != "NFO-OPT":
                continue
            key = (
                r["exchange_token"],
                r["name"],
                r["expiry"],
                float(r["strike"]),
                r["instrument_type"],
                int(r["lot_size"]),
            )
            value = ("NFO:" + r["tradingsymbol"], int(r["instrument_token"]))
        elif provider == "Dhan":
            if (r["EXCH_ID"], r["SEGMENT"], r["INSTRUMENT"]) != ("NSE", "D", "OPTSTK"):
                continue
            key = (
                r["SECURITY_ID"],
                r["UNDERLYING_SYMBOL"],
                r["SM_EXPIRY_DATE"],
                float(r["STRIKE_PRICE"]),
                r["OPTION_TYPE"],
                float(r["LOT_SIZE"]),
            )
            value = (r["SECURITY_ID"], r["UNDERLYING_SECURITY_ID"])
        else:
            raise ValueError("Unknown quote provider")
        result[key] = None if key in result else value
    if not result:
        raise ValueError("Empty directory")
    return result


def match(directory, plan):
    return directory.get(
        tuple(plan[k] for k in ("token", "symbol", "expiry", "strike", "kind", "lot"))
    )


def download(provider):
    # Public instrument reference only. Broker auth headers are never sent here.
    r = requests.get(DIRECTORIES[provider], timeout=(5, 20), allow_redirects=False)
    if r.status_code != 200:
        raise ValueError("Directory unavailable")
    return directory(provider, r.content)


def snapshots(provider, credentials, selected):
    """Batch snapshots for the two providers that include last trade times."""
    key, token = credentials
    if not selected or not (key and token):
        return {}
    if provider == "Zerodha":
        auth = {"X-Kite-Version": "3", "Authorization": f"token {key}:{token}"}
        r = requests.get(
            "https://api.kite.trade/quote",
            headers=auth,
            params=[("i", v[0]) for v in selected.values()],
            timeout=(3, 6),
            allow_redirects=False,
        )
    elif provider == "Dhan":
        auth = {"client-id": key, "access-token": token, "Accept": "application/json"}
        r = requests.post(
            "https://api.dhan.co/v2/marketfeed/quote",
            headers=auth,
            json={"NSE_FNO": [int(v[0]) for v in selected.values()]},
            timeout=(3, 6),
            allow_redirects=False,
        )
    else:
        raise ValueError("Unknown provider")
    if r.status_code in (401, 403):
        raise PermissionError("Session rejected")
    if r.status_code != 200:
        raise ValueError("Unavailable")
    obj = r.json()
    if obj.get("status") != "success":
        raise ValueError("Invalid response")
    if provider == "Dhan":
        by_id = obj["data"]["NSE_FNO"]
        return {k: by_id[v[0]] for k, v in selected.items() if v[0] in by_id}
    return {
        k: obj["data"][v[0]]
        for k, v in selected.items()
        if obj["data"].get(v[0], {}).get("instrument_token") == v[1]
    }


def active(now):
    day = now.date()
    return (
        day.year in (2026, 2027)
        and day.isoformat() >= "2026-12-29"
        and day.isoformat() != "2027-10-29"
        and session(day)
        and time(9, 15) <= now.time() < time(15, 30)
    )


def trade_values(q):
    """Validate the premium and its exchange timestamp for a quote check or monitor."""
    try:
        stamp = datetime.fromisoformat(q["last_trade_time"])
        stamp = stamp.astimezone(IST) if stamp.tzinfo else stamp.replace(tzinfo=IST)
        ltp = float(q["last_price"])
        op, hi, lo = [float(q["ohlc"][k]) for k in ("open", "high", "low")]
        if not all(isfinite(x) and x > 0 for x in (op, hi, lo, ltp)) or not (
            lo <= op <= hi and lo <= ltp <= hi
        ):
            return None
    except (TypeError, KeyError, ValueError, OverflowError, OSError):
        return None
    return stamp, ltp, op, hi, lo


def assess(p, q, now, held=False):
    """A breached level is a historical touch. Never suggest chasing a stale print."""
    if not active(now) or (not held and p["due"] != now.date().isoformat()):
        return None
    values = trade_values(q)
    if not values:
        return None
    stamp, ltp, op, hi, lo = values
    if not 0 <= (now - stamp).total_seconds() <= 30 or not active(stamp):
        return None
    result = dict(ltp=ltp, stamp=stamp.strftime("%H:%M:%S"), statuses=[])
    if held:
        legs = {"Swing": p["Swing"]}
        result["state"] = "Carried swing"
    else:
        fill, result["state"] = entry_price(p, op, hi)
        if not fill:
            return result
        result["entry"] = fill
        legs = {k: levels(fill, p["lot"], k) for k in STYLES}
    for k, t in legs.items():
        if held and op >= t["target"]:
            status = "Opened above target"
        elif lo <= t["stop"]:
            status = (
                "Stop touched · sequence uncertain"
                if hi >= t["target"] or (not held and op < p["trigger"])
                else "Stop touched"
            )
        elif hi >= t["target"]:
            status = "Target touched"
        else:
            status = "Watching"
        result["statuses"].append((k, status, t["stop"], t["target"]))
    return result
