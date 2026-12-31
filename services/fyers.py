"""FYERS individual non-trading app. Login exchange and market data only."""

from datetime import datetime, timedelta
from hashlib import sha256
import secrets
from threading import Lock
from time import monotonic
from urllib.parse import urlencode
from weakref import WeakValueDictionary
from zoneinfo import ZoneInfo

import requests

IST = ZoneInfo("Asia/Kolkata")
REDIRECT = "https://stock-intelligence-platform-fvcw7c2exycbpuec9bsphk.streamlit.app/"
DASHBOARD = "https://fyers.in/web/api-dashboard/user-apps"
AUTH = "https://api-t1.fyers.in/api/v3/"
DEPTH = "https://api-t1.fyers.in/data/depth"


class Pending:
    """The unlocked tab owns this short-lived ticket. Never put tokens in it."""

    def __init__(self, app_id):
        self.app_id = app_id
        self.state = secrets.token_hex(32)
        self.deadline = monotonic() + 600
        self.code = None

    def url(self):
        return (
            AUTH
            + "generate-authcode?"
            + urlencode(
                dict(
                    client_id=self.app_id,
                    redirect_uri=REDIRECT,
                    response_type="code",
                    state=self.state,
                )
            )
        )


class Relay:
    """Link a redirect in a new browser tab to its originating scanner, once."""

    def __init__(self):
        self.lock = Lock()
        self.pending = WeakValueDictionary()

    def begin(self, app_id):
        ticket = Pending(app_id)
        with self.lock:
            self.pending[ticket.state] = ticket
        return ticket

    def deliver(self, state, code):
        with self.lock:
            ticket = self.pending.pop(state, None)
            if ticket is None or monotonic() >= ticket.deadline:
                return False
            ticket.code = code
            return True

    def take(self, ticket):
        with self.lock:
            self.pending.pop(ticket.state, None)
            code, ticket.code = ticket.code, None
            return code if monotonic() < ticket.deadline else None


def expiry(now):
    now = now.astimezone(IST)
    boundary = now.replace(hour=6, minute=30, second=0, microsecond=0)
    return boundary if now < boundary else boundary + timedelta(days=1)


def exchange(app_id, secret, code):
    response = requests.post(
        AUTH + "validate-authcode",
        json=dict(
            grant_type="authorization_code",
            appIdHash=sha256(f"{app_id}:{secret}".encode()).hexdigest(),
            code=code,
        ),
        timeout=(3, 6),
        allow_redirects=False,
    )
    if response.status_code != 200:
        raise PermissionError()
    body = response.json()
    token = body.get("access_token")
    if (
        body.get("s") != "ok"
        or body.get("code") != 200
        or not isinstance(token, str)
        or not token.strip()
        or not token.isprintable()
    ):
        raise PermissionError()
    return token.strip()


class LimitReached(Exception):
    pass


def depth(credentials, contract):
    app_id, token = credentials
    ticker, _ = contract
    response = requests.get(
        DEPTH,
        params={"symbol": ticker, "ohlcv_flag": 1},
        headers={
            "Authorization": f"{app_id}:{token}",
            "version": "3",
            "Content-Type": "application/json",
        },
        timeout=(3, 5),
        allow_redirects=False,
    )
    if response.status_code == 429:
        raise LimitReached()
    if response.status_code in (401, 403):
        raise PermissionError()
    body = response.json()
    if body.get("code") in (-8, -15, -16, -17):
        raise PermissionError()
    if body.get("code") == -429:
        raise LimitReached()
    if response.status_code != 200 or body.get("s") != "ok":
        raise ValueError("No market depth")
    quote = body["d"].get(ticker)
    if not quote or quote.get("s", "ok") != "ok":
        return None
    return dict(
        last_trade_time=datetime.fromtimestamp(int(quote["ltt"]), IST).isoformat(),
        last_price=quote["ltp"],
        ohlc=dict(open=quote["o"], high=quote["h"], low=quote["l"]),
    )


class CheckTooSoon(Exception):
    pass


def check_once(rotation, credentials, instrument):
    """Manual checks share the broker pause but never change the watchlist queue."""
    if rotation.paused:
        raise LimitReached()
    now = monotonic()
    if now < getattr(rotation, "next_manual", 0):
        raise CheckTooSoon()
    rotation.next_manual = now + 5
    try:
        return depth(credentials, instrument)
    except LimitReached:
        rotation.paused = True
        raise


class Rotation:
    """Only keep quotes in the signed-in Streamlit session. One depth call per tick."""

    def __init__(self):
        self.next_call = 0
        self.quotes = {}
        self.charts = {}
        self.next_history = 0
        self.checked = {}
        self.paused = False

    def poll(self, credentials, selected):
        self.fresh_key = None
        now = monotonic()
        if self.paused:
            raise LimitReached()
        if selected and now >= self.next_call:
            # With five-second ticks, leave a small margin for timer jitter.
            # A full 375-minute session stays under the 5,000 Standard data calls.
            self.next_call = now + 4.8
            key = min(selected, key=lambda k: self.checked.get(selected[k], -1))
            contract = selected[key]
            self.checked[contract] = now
            self.quotes.pop(contract, None)
            try:
                self.quotes[contract] = depth(credentials, contract)
                self.fresh_key = key
            except LimitReached:
                self.paused = True
                raise
        return {k: self.quotes.get(v) for k, v in selected.items()}


def five_minute(credentials, symbol, boundary):
    """One stock history query. The last requested bar starts before the boundary."""
    import re

    if not re.fullmatch(r"[A-Z0-9&.\-]{1,30}", symbol):
        raise ValueError("Invalid equity")
    app_id, token = credentials
    response = requests.get(
        "https://api-t1.fyers.in/data/history",
        params=dict(
            symbol=f"NSE:{symbol}-EQ",
            resolution="5",
            date_format="0",
            range_from=str(int((boundary - timedelta(days=12)).timestamp())),
            range_to=str(int(boundary.timestamp()) - 1),
            cont_flag="0",
        ),
        headers={
            "Authorization": f"{app_id}:{token}",
            "version": "3",
            "Content-Type": "application/json",
        },
        timeout=(3, 5),
        allow_redirects=False,
    )
    if response.status_code == 429:
        raise LimitReached()
    if response.status_code in (401, 403):
        raise PermissionError()
    data = response.json()
    if data.get("code") == -429:
        raise LimitReached()
    if data.get("code") in (-8, -15, -16, -17):
        raise PermissionError()
    if response.status_code != 200 or data.get("s") != "ok":
        raise ValueError("Stock candles unavailable")
    return data["candles"]
