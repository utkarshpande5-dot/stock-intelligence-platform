"""FYERS login on the broker's site. The report tab alone can consume the code."""

from datetime import datetime
from hashlib import sha256
from time import monotonic

import streamlit as st

from services import fyers, saved_scan


@st.cache_resource(show_spinner=False)
def relay():
    # Shared across browser tabs. Weak references to one-time tickets only.
    return fyers.Relay()


def disconnect():
    pending = st.session_state.pop("fy_pending", None)
    if pending:
        relay().take(pending)
    for key in ("fy_auth", "fy_rotation", "fy_notice"):
        st.session_state.pop(key, None)


def current(book):
    unlocked = st.session_state.get("unlocked_scan")
    if not unlocked or unlocked[1].get("options", {}) != book:
        return False
    if (
        not saved_scan.FILE.exists()
        or sha256(saved_scan.FILE.read_bytes()).hexdigest() != unlocked[0]
    ):
        disconnect()
        st.rerun()
    return True


def callback():
    params = st.query_params
    states, codes = params.get_all("state"), params.get_all("auth_code")
    status = params.get_all("s")
    params.clear()
    ok = (
        len(states) == len(codes) == 1
        and len(states[0]) == 64
        and 0 < len(codes[0]) <= 8192
        and status in ([], ["ok"])
        and relay().deliver(states[0], codes[0])
    )
    st.title("FYERS sign-in")
    if ok:
        st.success(
            "Response received. Return to the original F&O scanner tab to finish signing in. You can close this tab."
        )
    else:
        st.warning(
            "This link is invalid, cancelled or expired. Start again from your unlocked F&O scanner."
        )
    st.caption(
        "Keep the sign-in link private. Do not share the address or a screenshot."
    )


def config():
    try:
        section = st.secrets.get("fyers", {})
        return (
            str(section.get("app_id", "")).strip(),
            str(section.get("secret_key", "")).strip(),
        )
    except (FileNotFoundError, AttributeError):
        return "", ""


def credentials(now):
    session = st.session_state.get("fy_auth")
    if session:
        app_id, token, expires = session
        if now < expires and app_id == config()[0]:
            return app_id, token
        disconnect()
        st.session_state["fy_notice"] = (
            "FYERS sign-in expired or changed. Sign in again."
        )
    return "", ""


def setup():
    with st.expander("Set up FYERS on this website"):
        st.write(
            "Use a private dashboard. In the FYERS API Dashboard create a Non-Trading App with Market Data access. Copy this exact redirect URL, including the final slash."
        )
        st.code(fyers.REDIRECT, language=None)
        st.link_button("Open FYERS API Dashboard", fyers.DASHBOARD)
        st.write(
            "In Streamlit, open Manage app → Settings → Secrets. Keep existing settings and add this section once at the end. Replace the placeholders privately and save."
        )
        st.code(
            '[fyers]\napp_id = "your-full-app-id"\nsecret_key = "your-secret-key"',
            language="toml",
        )
        st.caption(
            "Reopen the scanner to sign in. Never put keys in chat, GitHub or the report password field."
        )


@st.fragment(run_every=3)
def sign_in(book):
    if not current(book):
        return
    app_id, secret = config()
    if not (app_id and secret) or st.session_state.get("fy_auth"):
        return
    ticket = st.session_state.get("fy_pending")
    if ticket and (ticket.app_id != app_id or ticket.deadline <= monotonic()):
        disconnect()
        ticket = None
        st.warning("This sign-in link expired. Use the new link below.")
    if not ticket:
        ticket = relay().begin(app_id)
        st.session_state["fy_pending"] = ticket
    if ticket.code:
        code = relay().take(ticket)
        st.session_state.pop("fy_pending", None)
        try:
            if not code:
                raise PermissionError()
            token = fyers.exchange(app_id, secret, code)
        except Exception:
            st.session_state["fy_notice"] = (
                "FYERS could not complete sign-in. Check the app ID, secret and redirect URL, then retry."
            )
        else:
            if current(book):
                st.session_state["fy_auth"] = (
                    app_id,
                    token,
                    fyers.expiry(datetime.now(fyers.IST)),
                )
                st.session_state["fy_rotation"] = fyers.Rotation()
        st.rerun()
    st.link_button("Sign in with FYERS", ticket.url(), type="primary")
    st.caption(
        "Complete daily verification with FYERS after 6:30 am IST. Leave this tab open and return here after signing in. Allow a few seconds for the connection."
    )
    if st.button("Restart sign-in"):
        disconnect()
        st.rerun()
