"""Private after-close reports for the existing tablet dashboard."""
import base64
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import zlib

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

FILE = Path(__file__).resolve().parent.parent / "data" / "latest.scan"
VERSION = b"SIT1"
MAX_BYTES = 64_000_000


def cipher(password, salt):
    # RFC 9106 second recommended Argon2id configuration (64 MiB).
    key = Argon2id(salt=salt, length=32, iterations=3, lanes=4,
                   memory_cost=64 * 1024).derive(password.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


def pack(report, password):
    if len(password.strip()) < 20:
        raise ValueError("A separate report password of at least 20 characters is required.")
    salt = os.urandom(16)
    raw = json.dumps(report, ensure_ascii=False, separators=(",",":"), allow_nan=False).encode()
    if len(raw)>MAX_BYTES:
        raise ValueError("Report too large")
    return VERSION + salt + cipher(password,salt).encrypt(zlib.compress(raw, 6))


def unpack(blob, password):
    if not blob.startswith(VERSION) or len(blob) < 100 or len(blob)>MAX_BYTES*2:
        raise InvalidToken
    body = cipher(password, blob[4:20]).decrypt(blob[20:])
    obj = zlib.decompressobj()
    data = obj.decompress(body, MAX_BYTES+1)
    if not obj.eof or len(data)>MAX_BYTES:
        raise InvalidToken
    result = json.loads(data)
    if result.get("format") != 1 or not isinstance(result.get("rows"),list):
        raise InvalidToken
    return result


def track_versions(report, prior):
    """Store only the last 20 distinct session summaries in the encrypted report."""
    lab=report.get("strategies",{})
    if not lab:
        return
    history=(prior or {}).get("strategies",{}).get("history",[])
    model=lab.get("ai")
    if not model:
        lab["history"]=history
        return
    rules=model["conditions"]
    previous=[r for r in history if (r["session"],r["scope"])!=(report["session"],report["scope_id"])]
    settings=[report["scope_id"],lab["config"],model.get("family","Original"),rules]
    version=sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()[:10]
    current=dict(session=report["session"],scope=report["scope_id"],version=version,
                 family=model.get("family","Original"),status=model["status"],mean=model["test"]["mean"],trades=model["test"]["trades"],
                 rules=rules,signals=len(model["picks"]))
    lab["history"]=[current,*previous][:20]


def publish(report, password, path=FILE):
    prior=None
    if path.exists():
        prior = unpack(path.read_bytes(), password)
        if prior["session"] > report["session"]:
            return False
        if (prior["session"] == report["session"] and prior["scope_id"] == report["scope_id"]
                and prior["screenable"] > report["screenable"]):
            return False
    track_versions(report,prior)
    blob = pack(report,password)
    if unpack(blob,password) != report:
        raise RuntimeError("Report validation failed.")
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp = path.with_suffix(".scan.tmp")
    tmp.write_bytes(blob)
    tmp.replace(path)
    return True


def panel(research, now, mode="Daily report"):
    import streamlit as st
    from services.market_panel import _results
    st.subheader(mode)
    st.caption("NSE + BSE · Cash equities · Scheduled for weekdays at 5:37 pm IST")
    state = st.session_state
    if not FILE.exists():
        state.pop("last_hour_check",None)
        state.pop("unlocked_scan",None)
        st.info("No saved scan yet. Add the SCAN_PASSWORD secret in GitHub, install the After close workflow, then run it once from Actions.")
        return
    blob = FILE.read_bytes()
    version = sha256(blob).hexdigest()
    if state.get("unlocked_scan",(None,))[0] != version:
        state.pop("last_hour_check",None)
        state.pop("unlocked_scan",None)
        with st.form("open_scan",clear_on_submit=True):
            secret = st.text_input("Report password",type="password",max_chars=256,
                                   help="Use the separate SCAN_PASSWORD you set in GitHub Actions. Never enter broker or GitHub credentials.")
            submit = st.form_submit_button("Open report",type="primary")
        if not submit:
            return
        try:
            doc = unpack(blob,secret)
        except Exception:
            st.error("Unable to open this report. Check your report password and the most recent workflow run.")
            return
        state["unlocked_scan"] = (version,doc)
        st.rerun()
    doc = state["unlocked_scan"][1]
    if st.button("Lock report"):
        state.pop("last_hour_check",None)
        state.pop("unlocked_scan",None)
        st.rerun()
    day = date.fromisoformat(doc["session"])
    st.markdown(f"**{doc['scope']}** · Session **{day:%d %b %Y}**")
    st.caption(f"Scan started {doc['started']} · {doc['trigger']} · Close ≥ ₹{doc['price']:,.2f} · "
               f"20-day average volume ≥ {doc['volume']:,}")
    if day < now.date():
        st.warning(f"Saved session is {day:%d %b %Y}. Check for a newer trading day before using it.")
    if doc["reason"]:
        st.warning("Partial scan. " + doc["reason"])
    attempts = len(doc["rows"])
    st.progress(attempts/doc["requested"],text=f"{attempts:,} / {doc['requested']:,} listings attempted")
    if doc["scope"]=="Starter check":
        st.info("The starter list checks ten listings. Market-wide scanning is a separate setting.")
    if mode in ("First green","Trend formula"):
        from services.first_panel import show
        show(doc,mode)
        return
    if mode == "Fund accumulation":
        from services.fund_panel import show
        show(doc)
        return
    if mode != "Daily report":
        from services.strategy_panel import show
        show(doc, mode)
        return
    st.caption("These are local interpretations of the seven rules. Missing FII or EPS values cannot confirm a match. "
               "The on-demand news and external charts below may be newer than this report.")
    _results(doc["rows"],doc["rules"],research,doc["price"],doc["volume"])
