"""Tablet-friendly control panel for private research."""
import hashlib
from io import BytesIO

import pandas as pd
import streamlit as st

from screeners.personal import RULES, NAMES, FACTS
from services.market_scan import MASTER, SAMPLE, directory, parse_master, choose_list, load_facts, check, rank


def _starter():
    # Keeps the price and technical checks usable through an instrument-file outage.
    # Deliberately omit eligibility if the instrument file is unavailable.
    labels = {"TCS":"Tata Consultancy Services", "ICICIBANK":"ICICI Bank",
              "HDFCBANK":"HDFC Bank", "RELIANCE":"Reliance Industries", "INFY":"Infosys",
              "BEL":"Bharat Electronics", "LT":"Larsen & Toubro", "HAL":"Hindustan Aeronautics"}
    return pd.DataFrame([dict(ticker=t, name=labels[t[:-3]], exchange="NSE" if t.endswith(".NS") else "BSE",
                              symbol=t[:-3], isin="starter-"+t[:-3], code="", series="", member=None)
                         for t in SAMPLE])


def _options():
    with st.expander("Your seven screening rules"):
        st.caption("Local interpretations of your saved links. Chartink results can differ. "
                   "BSE checks extend the cash filters to BSE data. Narrow range uses only eligible NSE shares.")
        enabled = st.multiselect("Active rules", NAMES, default=NAMES)
        for name, slug, explanation in RULES:
            st.markdown(f"**[{name}](https://chartink.com/screener/{slug})**  \n{explanation}")
        st.caption("Weekly and monthly calculations use the latest completed daily bar in each period, "
                   "including the current week and month. Those two periods can still change.")
    with st.expander("Optional data and settings"):
        extra = st.checkbox("Look up a missing market cap or final 15-minute close on Yahoo", value=True)
        st.caption("Market cap uses Yahoo's current INR estimate. For dated values, supply your own file. "
                   "Missing FII or EPS checks remain unresolved unless provided below.")
        st.download_button("Download input template", (",".join(["ticker","session"]+FACTS)+"\n").encode(),
                           "supplement.csv", "text/csv")
        st.caption("One row per ticker and ISO session date, e.g. TCS.NS and 2026-12-24. "
                   "Use market cap in ₹ crore, final 15-minute close in ₹, three quarters of FII ownership (%) "
                   "and four years of diluted EPS after extraordinary items (₹), newest first. "
                   "Only use data available by that close. Leave missing fields blank.")
        upload = st.file_uploader("Optional dated supplement", type=["csv"])
        st.caption("Only the input columns shown in the template are accepted. Never upload account data.")
        st.markdown(f"[Download the Dhan security directory]({MASTER}) if automatic loading fails.")
        custom = st.file_uploader("Optional Dhan detailed instrument CSV",type=["csv"])
    return enabled, extra, upload, custom


def _coverage(audit,checked,enabled,price,volume):
    """Exclusive pre-screen reasons. One screened listing may lack several inputs."""
    excluded=audit.loc[~checked].copy()
    reason=excluded.status.copy()
    missing=excluded.session.fillna("").eq("")
    reason.loc[missing]="No session returned"
    filtered=excluded.status.eq("Below price or volume filter")
    if filtered.any() and {"close","avg_volume"}.issubset(excluded):
        low=excluded.close.lt(price)
        thin=excluded.avg_volume.lt(volume)
        reason.loc[filtered & low & thin]="Below price and volume minimums"
        reason.loc[filtered & low & ~thin]="Below minimum price"
        reason.loc[filtered & ~low & thin]="Below minimum volume"
    rows=[]
    def add(group, label, items):
        rows.append({"Group":group,"Reason":label,"Total":len(items),
                     "NSE":int(items.exchange.eq("NSE").sum()),"BSE":int(items.exchange.eq("BSE").sum())})
    add("Overview","Attempted",audit)
    add("Overview","Excluded",excluded)
    add("Overview","Screened",audit.loc[checked])
    add("Overview","All rules resolved",audit.loc[checked & audit.evaluated.eq(len(enabled))])
    add("Overview","Incomplete",audit.loc[checked & audit.evaluated.lt(len(enabled))])
    for label,items in excluded.groupby(reason):
        add("Exclusions",label,items)
    for name in enabled:
        unknown=checked & ~audit[name].isin(["Match","No"])
        for label,items in audit.loc[unknown].groupby(name,dropna=False):
            add("Inputs",f"{name} · {label}",items)
    return pd.DataFrame(rows)


def _results(rows, enabled, research, price=20., volume=50_000):
    audit, winners = rank(rows, enabled)
    checked = audit.status.isin(["Matched","No rule matched","Some inputs missing"])
    unresolved = audit.status.eq("Some inputs missing").sum()
    c1,c2,c3 = st.columns(3)
    c1.metric("Listings screened",int(checked.sum()))
    c2.metric("Unique matches",len(winners))
    c3.metric("Incomplete checks",int(unresolved))
    st.caption(f"Latest loaded session {max(audit.session) or 'unavailable'} · "
               f"{len(audit)-int(checked.sum())} excluded before screening. "
               "Incomplete checks count listings with at least one unresolved rule.")
    with st.expander("Scan coverage"):
        summary=_coverage(audit,checked,enabled,price,volume)
        for group,title in [("Overview","Listings by exchange"),("Exclusions","Why listings were excluded"),
                            ("Inputs","What the rules need")]:
            part=summary[summary.Group.eq(group)].drop(columns="Group")
            if not part.empty:
                st.markdown("**"+title+"**")
                if group=="Inputs":
                    st.caption("One listing can lack several inputs. These counts may overlap.")
                st.table(part.rename(columns={"Reason":"Category"}).set_index("Category"))
        st.caption("FII and EPS need dated supplementary data. Short histories cannot supply longer windows. "
                   "Rows without a session are already included in exclusions.")
        st.download_button("Save coverage summary",summary.to_csv(index=False).encode("utf-8-sig"),
                           "coverage_summary.csv","text/csv")
    if not winners.empty:
        st.subheader("Ranked shortlist")
        st.caption("One row per ISIN. Ranking uses matches, then resolved rules, then NSE on a tie. "
                   "The two exchanges never share a match count.")
        min_matches=st.selectbox("Minimum rule matches",list(range(1,len(enabled)+1)))
        complete=st.checkbox("Hide shortlist rows with unresolved rules")
        winners=winners[winners["count"]>=min_matches]
        if complete:
            winners=winners[winners.evaluated.eq(len(enabled))]
        st.caption(f"{len(winners):,} shortlisted securities shown. Filters apply after ranking.")
        view = winners[["ticker","count","evaluated","close","matched_screeners"]].copy()
        view.columns = ["Listing","Matches","Resolved","Close (₹)","Rules"]
        st.dataframe(view, hide_index=True, column_config={"Close (₹)":st.column_config.NumberColumn(format="%.2f")})
    elif not checked.any():
        st.warning("No listings could be screened. Check data availability and filters below.")
    elif unresolved:
        st.info("No confirmed matches so far. Some rules still need inputs.")
    else:
        st.info("No matches in the screened listings.")
    st.subheader("Rule check")
    st.caption("Match means all conditions passed. No means at least one failed. Need indicates missing data. "
               "A dash indicates the listing was excluded. Scroll across for all rules.")
    cols = ["ticker","status","session","days","count","evaluated",*enabled,"sources","isin","name",
            "close","avg_volume","series","code"]
    table = audit[[c for c in cols if c in audit]].rename(columns={
        "ticker":"Listing","status":"Status","days":"Days","session":"Session","count":"Matches",
        "evaluated":"Resolved","sources":"Supplement","isin":"ISIN","name":"Company","series":"Series",
        "code":"Exchange code","close":"Close","avg_volume":"Average volume"})
    st.dataframe(table, hide_index=True)
    # Text fields from the security directory may contain spreadsheet metacharacters.
    safe = table.copy()
    for col in ("Company","Listing","Series","Exchange code"):
        if col in safe:
            safe[col] = safe[col].astype(str).str.replace(r"^(\s*[=+@-])",r"'\1",regex=True)
    st.download_button("Save checks as CSV",safe.to_csv(index=False).encode("utf-8-sig"),
                       "cash_equity_checks.csv","text/csv")
    if not winners.empty:
        research(winners, False, custom=True)


def panel(exchanges, price, volume, now, session_limit, clean_bars, indicators, research):
    st.subheader("Market scanner")
    st.caption("Personal use only · Dhan security directory · Yahoo Finance daily prices · No orders")
    if not exchanges:
        st.info("Select at least one exchange.")
        return
    mode = st.selectbox("Scan list",["Starter check", "Select listings", "Cash equity directory"])
    enabled, extra, upload, custom = _options()
    if not enabled:
        st.info("Enable at least one rule.")
        return
    content = upload.getvalue() if upload else b""
    try:
        facts = load_facts(content)
    except Exception:
        st.error("Check the supplement dates, headers and numbers against the template.")
        return
    today, cutoff = now.date(), session_limit(now)
    try:
        with st.spinner("Loading the NSE and BSE security directory…"):
            names = parse_master(BytesIO(custom.getvalue()),today) if custom else directory(today)
        active = names[names.exchange.isin(exchanges)]
        if any(ex not in set(active.exchange) for ex in exchanges):
            raise ValueError("Exchange absent")
        st.caption("Directory only · "+"  ·  ".join(
            [f"{x} {int((active.exchange == x).sum()):,}" for x in exchanges]
            + [f"{active['isin'].nunique():,} unique ISINs"]))
    except Exception:
        if mode != "Starter check" or custom:
            st.error("Directory unavailable. Try again later or supply the detailed Dhan CSV in Optional data and settings.")
            return
        names = _starter()
        active = names[names.exchange.isin(exchanges)]
        st.warning("Directory unavailable. Using the named starter listings only. NSE group membership is unknown.")
    selection, primary = [], False
    if mode == "Select listings":
        labels = {x.ticker:f"{x.ticker} · {x['name']}" for _,x in active.iterrows()}
        selection = st.multiselect("Find a symbol or company", list(labels),format_func=labels.get)
    elif mode == "Cash equity directory":
        if len(exchanges)>1:
            primary = st.checkbox("Prefer NSE when a share is listed on both exchanges",value=False)
        st.caption("The directory includes ordinary shares and SMEs. Some securities lack a usable Yahoo ticker. "
                   "Review each batch. Only downloaded listings count as checked.")
        with st.expander("Browse the directory"):
            search = st.text_input("Search by ticker, name or ISIN").strip()
            browse = active
            if search:
                browse = active[(active.ticker+' '+active.name+' '+active['isin']).str.contains(search,case=False,regex=False)]
            st.dataframe(browse[["ticker","name","isin","series","code"]], hide_index=True)
    watch = choose_list(names,exchanges,mode,selection,primary)
    if not watch:
        st.info("Choose one or more listings to scan.")
        return
    batch = 10 if mode=="Starter check" else st.selectbox("Listings per batch", [10,25,50], index=1)
    state = st.session_state
    key = (mode,tuple(exchanges),price,volume,cutoff,tuple(enabled),extra,primary,
           hashlib.sha256(content).hexdigest(),tuple((x["ticker"],x["isin"],x["member"]) for x in watch))
    if state.get("personal_key") != key:
        state["personal_rows"] = []
        state["personal_key"] = key
    rows = state["personal_rows"]
    done = len(rows)
    st.caption(f"{len(watch):,} listings selected · Minimum 200 valid days · Close ≥ ₹{price:,.2f} · "
               f"20-day average volume ≥ {volume:,}. Today's bar is excluded before 16:30 IST.")
    if mode == "Starter check":
        st.caption("A small test across exchanges. Switch Scan list to pick your own shares or browse the directory.")
    remaining = len(watch)-done
    label = "Run stock scan" if not done else ("Scan next batch" if remaining else "Run again")
    left,right = st.columns([2,1])
    run = left.button(label,type="primary")
    if right.button("Reset results",disabled=not done):
        state["personal_rows"] = []
        st.rerun()
    if run:
        if not remaining:
            rows = state["personal_rows"] = []
            done = 0
        section = watch[done:done+batch]
        status = st.progress(0)
        for j, stock in enumerate(section):
            status.progress(j/len(section),text=f"Checking {stock['ticker']} · {j+1} of {len(section)}")
            record = check(stock,today,cutoff,price,volume,facts,enabled,clean_bars,indicators,supplement=extra)
            rows.append(record)
            if "RateLimit" in record["status"]:
                st.warning("The provider limited downloads. Pause and retry later.")
                break
        status.empty()
        st.rerun()
    st.progress(len(rows)/len(watch),text=f"{len(rows):,} / {len(watch):,} listings attempted in this session")
    if len(watch) > batch:
        st.caption("Use Scan next batch to extend the ranking. A session reset or a change of filters clears it. "
                   "Export your checks before closing the tab.")
    if rows:
        _results(rows,enabled,research,price,volume)
