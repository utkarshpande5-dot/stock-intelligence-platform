"""Open the private scan, then send it only to the requested screen."""
from datetime import date
from hashlib import sha256
from services import saved_scan as storage

STUDIES = ("First green", "Trend formula")
STRATEGIES = ("Swing strategy", "AI strategy lab", "Market & sectors", "Trade history")
PAGES = ("Data & market regime", "Multi-factor test", "Daily report", "Fund accumulation", *STUDIES, *STRATEGIES)


def panel(research, now, mode="Daily report"):
    import streamlit as st
    from services.market_panel import _results
    if mode not in PAGES:
        st.error("This report screen is unavailable. Refresh the app and choose a report again.")
        return
    st.subheader(mode)
    st.caption("NSE + BSE · Cash equities · Scheduled for weekdays at 5:37 pm IST")
    state = st.session_state
    if not storage.FILE.exists():
        state.pop("last_hour_check",None)
        state.pop("unlocked_scan",None)
        st.info("No saved scan yet. Add the SCAN_PASSWORD secret in GitHub, install the After close workflow, then run it once from Actions.")
        return
    blob = storage.FILE.read_bytes()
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
            doc = storage.unpack(blob,secret)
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
    if mode == "Data & market regime":
        from services.regime_panel import show
        show(doc)
        return
    if mode == "Multi-factor test":
        from services.factor_panel import show
        show(doc)
        return
    if mode in STUDIES:
        from services.first_panel import show
        show(doc,mode)
        return
    if mode == "Fund accumulation":
        from services.fund_panel import show
        show(doc)
        return
    if mode in STRATEGIES:
        from services.strategy_panel import show
        show(doc, mode)
        return
    st.caption("These are local interpretations of the seven rules. Missing FII or EPS values cannot confirm a match. "
               "The on-demand news and external charts below may be newer than this report.")
    _results(doc["rows"],doc["rules"],research,doc["price"],doc["volume"])
