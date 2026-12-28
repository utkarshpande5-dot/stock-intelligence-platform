"""Read-only stock research views for the encrypted daily report."""
from datetime import date, timedelta
from urllib.parse import quote
import pandas as pd
import streamlit as st
from screeners.swing import levels
from services.research_views import describe, contest, confirmation, context_view, trade_view


def _summary(s):
    if not s["trades"]:
        st.caption("No completed examples in this period.")
        return
    a,b,c=st.columns(3)
    a.metric("Paper trades",f"{s['trades']:,}")
    b.metric("Mean after costs",f"{s['mean']:+.3f} R")
    c.metric("Profitable trades",f"{s['win']:.1f}%")
    st.caption(f"{s['shares']:,} securities · {s['dates']:,} signal dates · "
               f"{s['targets']:,} targets · {s['stops']:,} stops · {s['timed']:,} time exits · "
               f"Worst trade {s['worst']:+.2f} R")


def _comparison(pairs):
    rows=[{"Sample":label,"Trades":s["trades"],"Mean R":s["mean"],"Positive (%)":s["win"],
           "ISINs":s["shares"],"Signal dates":s["dates"]} for label,s in pairs]
    st.dataframe(pd.DataFrame(rows), hide_index=True,
                 column_config={"Mean R":st.column_config.NumberColumn(format="%.3f")})


def _plan(cfg):
    st.markdown(f"**Paper entry** · Next open within {cfg['max_gap_atr']:g} ATR of the signal close. "
                "Skip opening prices outside this range.")
    st.markdown(f"**Exit** · Stop {cfg['stop_atr']:g} ATR below the fill. Aim for "
                f"{cfg['reward']:g} times the planned loss after assumed costs. "
                f"Close any open trade at the end of bar {cfg['hold']}.")
    st.caption(f"ATR is the 14-bar simple average of true range. Round-trip cost assumption "
               f"{cfg['cost']:.2%} of entry. R is the distance from entry to stop plus this cost. "
               "Actual fills and charges can differ. A gap can lose more than 1 R.")


def _watch(rows,cfg,conditions,market=None):
    st.markdown("#### Paper watchlist")
    if not rows:
        st.info("No eligible listing met all the conditions for this session.")
        return
    df=pd.DataFrame(rows)
    left,right=st.columns([1,2])
    venue=left.selectbox("Exchange",["Both","NSE","BSE"])
    query=right.text_input("Find a symbol or company").strip()
    if venue!="Both":
        df=df[df.exchange.eq(venue)]
    if query:
        df=df[(df.ticker+" "+df.name).str.contains(query,case=False,regex=False)]
    st.caption(f"{len(df):,} of {len(rows):,} securities · Sorted by volume relative to its prior average. "
               "One venue per ISIN, preferring NSE if both qualified.")
    if df.empty:
        st.info("Try a different exchange or clear the search.")
        return
    if market:
        hourly=market.get("hourly",{})
        context={r['ticker']:r for r in market['stocks']}
        def signal(ticker):
            item=context.get(ticker,{})
            dirs=[item.get('weekly'),item.get('daily'),hourly.get(ticker,{}).get('direction')]
            if not dirs[-1]: return "Unchecked"
            if None in dirs or 'Unknown' in dirs: return 'Unknown'
            return 'Bullish' if all(d=='Bullish' for d in dirs) else 'Other'
        df['agreement']=df.ticker.map(signal)
        st.caption("The W / D / H column uses stored weekly, daily and hourly readings. "
                   "Bullish means all three agree. An on-demand check appears below the table.")
    view=df[['ticker','close','volume_ratio','atr','previous_high','name']].copy()
    view.columns=['Listing','Close (₹)','Volume ×','ATR (₹)','Prior high (₹)','Company']
    if market:
        view.insert(1,"W / D / H",df.agreement)
    st.dataframe(view.round(2),hide_index=True)
    symbol=st.selectbox("Inspect a setup",df.ticker.tolist())
    r=df[df.ticker.eq(symbol)].iloc[0]
    if market:
        confirmation(market,symbol)
    with st.container(border=True):
        st.write(f"{r['name']} · {r.exchange}")
        if conditions:
            for line,(field,_,_) in zip(describe(conditions),conditions):
                st.write(f"{line}   ·   Observed {r[field]:.5f}")
            st.caption("Values are rounded for display. The tree compares the unrounded features.")
        else:
            st.write(f"Prior high ₹{r.previous_high:,.2f} · Volume {r.volume_ratio:.2f}× · "
                     f"Close at {r.strength:.1f}% of the day’s range · EMA 50 change {r.slope:+.2f}%")
        lo,hi=(r.close-cfg['max_gap_atr']*r.atr,r.close+cfg['max_gap_atr']*r.atr)
        st.markdown(f"**Next open range**  ₹{lo:,.2f} to ₹{hi:,.2f}")
        value=st.number_input("Hypothetical next open (₹)",min_value=.01,step=.05,
                              value=round(float(r.close),2),key=f"paper_{symbol}_{r.day}")
        if lo<=value<=hi:
            stop,target,risk=levels(value,r.atr,cfg)
            # Keep all digits visible in portrait mode with the sidebar open.
            st.metric("Model stop",f"₹{stop:,.2f}")
            st.metric("Model target",f"₹{target:,.2f}")
            st.metric("Risk per share",f"₹{risk:,.2f}")
            st.caption("The example starts at the signal close. Enter a hypothetical opening price to recalculate.")
        else:
            st.warning("Skip this setup under the opening gap rule.")
        tv=quote(f"{r.exchange}:{r.symbol}",safe="")
        st.link_button("View chart on TradingView",f"https://www.tradingview.com/chart/?symbol={tv}")


def show(doc,mode):
    from services.report_view import STRATEGIES
    if mode not in STRATEGIES:
        st.error("This page needs a different report screen. Refresh the app to load it.")
        return
    lab=doc.get("strategies")
    if not lab:
        st.info("This saved scan predates the strategy upgrade. Run After close once with "
                "configured selected, or wait for the next scheduled scan. Your Daily report still works.")
        return
    if 'config' not in lab:
        st.warning(lab.get('message','Strategy results unavailable.'))
        if lab.get('error'):
            st.caption("Calculation error · "+lab['error'])
        return
    if 'events' not in lab:
        st.warning("Legacy report. A Bhagyanagar India trade spanning 8 Oct 2026 may omit the Tieramet entitlement. "
                   "Run After close on Version 1.6 to refresh the study.")
    elif lab['events'] and mode in ('AI strategy lab','Trade history','Swing strategy'):
        with st.expander('Corporate action review · separate price histories'):
            st.write("A new share entitlement makes an unadjusted comparison misleading. "
                     "The model separates history at verified demergers. Any ten-bar window crossing "
                     "the boundary is excluded and indicators restart. Genuine unmarked gaps remain.")
            for event in lab['events']:
                st.write(f"{event['ticker']} · {event['date']} · {event['name']}")
            st.markdown("[Issuer filing]("+lab['events'][0]['url']+")")
            st.caption("Coverage is limited to events in the local register. Older stored summaries keep their original figures.")
    if mode in ("Market & sectors","Trade history"):
        if mode=="Market & sectors" and lab.get("market"):
            context_view(lab["market"])
        elif mode=="Trade history" and lab.get("ledgers"):
            trade_view(lab)
        else:
            st.info("This report has no Version 1.5 data for this page. Check the next after-close report.")
        return
    cfg=lab['config']
    ai_view=mode=="AI strategy lab"
    st.caption("Cash equities · Long only · End of day · Research only · No orders")
    st.write(f"{lab['eligible']:,} eligible listings for this session from {lab['processed']:,} histories. "
             f"Minimum close ₹{doc['price']:g}, 20-day average volume ≥ {doc['volume']:,} "
             "and close above the 200-day EMA. At least 200 usable bars required.")
    if lab['errors']:
        st.warning(f"{lab['errors']:,} histories could not be evaluated by the strategy engine.")
    if lab.get("message"):
        st.warning(lab["message"])
    if 'test_start' in lab:
        test_end=doc['session']
        train_end=str(date.fromisoformat(lab['test_start'])-timedelta(days=1))
        st.caption(f"Later test period · {lab['test_start']} to {test_end} · Only completed outcomes included")
    if ai_view:
        ai=lab.get("ai")
        if not ai:
            return
        if lab.get("competition"):
            contest(lab)
        else:
            st.info("This report uses the earlier single model. The next 1.5 scan will compare four strategies.")
        st.markdown("#### Learned entry rule")
        st.caption("Each successful scan refits a small regression tree on earlier data. "
                   "The tree chooses which indicators to use and where to split them. "
                   "The best training branch becomes the candidate. All its conditions must hold.")
        if ai['conditions']:
            with st.container(border=True):
                for i,rule in enumerate(describe(ai['conditions']),1):
                    st.write(f"{i}. {rule}")
                st.caption("Thresholds are rounded for display. Common eligibility and exit rules also apply.")
        if ai['checks']:
            st.warning("AI watchlist withheld for this session.")
            for reason in ai['checks']:
                st.write("• "+reason)
        else:
            st.success("Passed the research checks for this session. Paper use only.")
        st.markdown("#### Later test results")
        _summary(ai['test'])
        with st.expander("Compare rules and test periods",expanded=True):
            pairs=[("Common filter",ai["baseline"]),("Fixed breakout",lab["fixed_test"]),("AI rule",ai["test"])]
            if ai.get("halves"):
                pairs += [("AI · first half",ai["halves"][0]),("AI · second half",ai["halves"][1])]
            _comparison(pairs)
            st.caption(f"Training window · {lab['train_start']} to {train_end} · "
                       f"{ai['training']['trades']:,} non-overlapping examples. "
                       "The comparison covers the later period. Each method can select different trades.")
            st.caption("Release requires positive training results, 40 later trades across at least 20 dates "
                       "and 10 ISINs, five trades and a positive mean in each half, and a higher mean R "
                       "than the common filter. Missing coverage can also block release.")
        with st.expander("Paper entry and exits"):
            _plan(cfg)
        if not ai['checks']:
            _watch(ai['picks'],cfg,ai['conditions'],lab.get('market'))
        with st.expander("Rule history"):
            history=lab.get("history",[])
            if history:
                st.caption("Up to 20 saved session and scope combinations. The version changes when the "
                           "learned conditions or strategy settings change. Results are historical simulations.")
                if st.checkbox("Only show rules that passed for paper research"):
                    history=[h for h in history if h["status"]=="Paper research"]
                if not history:
                    st.caption("No saved rule passed these checks yet.")
                else:
                    st.dataframe(pd.DataFrame([{"Session":h['session'],"Family":h.get('family','Original'),"Scope":h["scope"],"Version":h['version'],
                    "Status":h["status"],"Setups":h["signals"],"Trades":h["trades"],"Mean R":h["mean"],
                    "Rule":" AND ".join(describe(h["rules"])) or "No rule"} for h in history]),hide_index=True)
            else:
                st.caption("Version history starts with the first saved model.")
    elif mode=="Swing strategy":
        st.markdown(f"#### {cfg['lookback']}-day breakout")
        with st.container(border=True):
            st.markdown(f"1. Close above the previous {cfg['lookback']} sessions’ highest high.\n"
                        "2. Close above EMA 50, EMA 50 above EMA 200, and EMA 50 rising over 20 sessions.\n"
                        f"3. Volume at least {cfg['volume_multiple']:g}× the previous {cfg['lookback']} sessions’ average.\n"
                        f"4. Close in the top {100-cfg['close_strength']:g}% of the daily range.")
            _plan(cfg)
        if 'fixed_test' in lab:
            st.markdown("#### Historical paper trades")
            _summary(lab['fixed_test'])
            if lab['fixed_test']['trades']<40:
                st.caption("Small sample. Treat this test as exploratory.")
        _watch(lab['fixed'],cfg,[],lab.get('market'))
    st.caption("Backtests are hypothetical. They do not measure future returns or portfolio performance.")
    with st.expander("Data limitations and simulation details"):
        st.write("Historical data come from the current directory. Missing and delisted shares, "
                 "corporate actions, low liquidity and revised prices can bias the results. "
                 "Models use one historical venue per ISIN, preferring NSE when examples are available.")
        st.write("Each method reserves the full holding window per security. Positions in different "
                 "companies can overlap. Missing opens and unfilled entries are excluded. A gap through "
                 "the stop uses the lower open. A gap beyond the target receives the target. If a bar "
                 "otherwise touches both, the stop counts first.")
        st.write("A rolling test is reused as dates advance. This is not an independent live record. "
                 "A rule can pass by chance. Check the session date and prices independently.")
