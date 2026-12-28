"""Streamlit views that run only after the saved scan has been unlocked."""
import pandas as pd
import streamlit as st

from screeners.competition import ADDITIONAL, COLUMNS, FAMILIES
from screeners.swing import FEATURES
from services.context import fetch_hour

LABELS={**FEATURES,**ADDITIONAL}


def describe(path):
    return [f"{LABELS.get(name,name)} {op} {cut:.4f}" for name,op,cut in path]


def _value(x,pattern='.2f',unit=''):
    return '—' if x is None else format(x,pattern)+unit


def contest(lab):
    board=lab['competition']
    chosen=board[0]
    st.markdown('#### Strategy competition')
    st.caption('Each family trains its own decision tree. Three earlier tests decide which family '
               'advances. Only that family receives a final test. A failed final test leaves the AI list empty.')
    view=[]
    for row in board:
        scores={f"Test {i}":v['mean'] for i,v in enumerate(row['windows'],1)}
        view.append({'Strategy':row['name'],'Passed': 'Yes' if row['qualified'] else 'No',
                     'Mean R':row['score'],**scores,'Valid':row['valid'],'Positive':row['positive']})
    st.dataframe(pd.DataFrame(view).round(3),hide_index=True)
    st.caption('Mean R gives equal weight to valid periods. A family needs all three periods valid, '
               'a positive mean overall and at least two profitable periods. Each period needs '
               '20 filled trades on 10 dates across five securities.')
    with st.expander("Walk-forward tests"):
        name=st.selectbox("Compare a family",list(FAMILIES))
        st.write(FAMILIES[name])
        periods=next(r['windows'] for r in board if r['name']==name)
        for i,r in enumerate(periods,1):
            with st.container(border=True):
                st.markdown(f"**Test {i}** · {r['start']} to {r['last']}")
                st.caption(f"Training began {r['train']} · {r['examples']:,} examples with outcomes before the test")
                st.write(" AND ".join(describe(r['conditions'])) or "No trainable rule in this window.")
                st.write(f"{r['trades']:,} trades · {_value(r['mean'],'+.3f',' R')} mean · "
                         f"{_value(r['profit_factor'])} profit factor · {_value(r['drawdown'],'.2f',' R')} drawdown")
                st.caption(f"{r['shares']} securities · {r['dates']} signal dates")
    st.markdown("**"+("Finalist" if chosen['qualified'] else "Diagnostic candidate")+" · "+chosen['name']+"**")
    st.write(FAMILIES[chosen['name']])
    st.caption("The final tree is refitted on the 720 days before the final test. Each new report "
               "moves the dates forward. Test windows can overlap those from previous reports.")


def _flow(row):
    if row['flow']>=.1:
        return "Buying pressure"
    if row['flow']<=-.1:
        return "Selling pressure"
    return "Mixed"


def confirmation(market,ticker):
    row=next((x for x in market['stocks'] if x['ticker']==ticker),None)
    if not row:
        st.caption("No same-session context for this listing.")
        return
    edge=next((s['edge'] for s in market['sectors'] if s['sector']==row['sector']),None)
    with st.container(border=True):
        st.markdown("**"+ticker+" · Trend and volume**")
        st.write(f"{row['sector']} · Relative strength {_value(edge,'+.2f',' pp')} · "
                 f"Market {market['regime'].lower()}")
        st.write(f"Weekly **{row['weekly']}** · Daily **{row['daily']}**")
        st.caption(f"{_flow(row)} · CMF {row['flow']:+.2f} · "
                   f"{row['volume']:.2f}× prior average · "+("Unusual volume" if row["volume"]>=2 else "Below 2× volume"))
        key=(ticker,market['session'])
        if st.button("Check hourly confirmation",help="Requests hourly prices for this listing only."):
            with st.spinner("Checking completed hourly bars…"):
                st.session_state['last_hour_check']=(key,fetch_hour(*key))
        prev=st.session_state.get('last_hour_check')
        detail=market.get('hourly',{}).get(ticker)
        if prev and prev[0]==key:
            detail=prev[1]
        elif detail:
            st.caption("Hourly result saved with this report.")
        if detail:
            hourly=detail['direction']
            st.write("Hourly **"+hourly+"** · "+detail['reason'])
            if hourly!='Unknown':
                st.caption(f"Hourly close ₹{detail['close']:,.2f} · Hourly EMA 20 ₹{detail['ema']:,.2f}")
            states={hourly,row['daily'],row['weekly']}
            if 'Unknown' in states:
                st.warning("Incomplete confirmation. One or more timeframes are missing.")
            elif states=={'Bullish'}:
                st.success("All three timeframes were bullish on this date.")
            elif states=={'Bearish'}:
                st.warning("All three timeframes were bearish on this date.")
            else:
                st.info("The three timeframes do not show one directional trend.")
        st.caption("Hourly confirmation is a separate review step. It does not change the historical tests or place an order.")


def context_view(market):
    st.caption("NSE and BSE cash equities · Direction of the scanned universe · Same-session data")
    a,b,c=st.columns(3)
    a.metric('Regime',market['regime'])
    b.metric('Above EMA 50',_value(market['above50'],'.1f','%'))
    c.metric('Above EMA 200',_value(market['above200'],'.1f','%'))
    st.caption(f"{market['count']:,} unique securities with usable history · "
               f"20-day median return {_value(market['median'],'+.2f','%')}. "
               "Dual listings count once, preferring NSE. The breadth calculation includes shares below the liquidity filter.")
    if market.get("notice"):
        st.warning(market["notice"])
    st.caption(f"{len(market.get('hourly',{}))} automatic hourly checks attempted. "
               "Up to 12 candidates are checked after a complete scan. Select any available ticker to check it separately.")
    with st.expander("How to read the indicators"):
        st.write("Bullish requires at least 60% above both moving averages, assessed separately, and a positive median "
                 "20-day return. Bearish requires both counts at or below 40% and a negative median. "
                 "Other combinations are sideways. At least 30 securities and adequate coverage are required.")
        st.write("Weekly uses the last completed Friday week versus EMA 10 and its one-week slope. "
                 "Daily compares close with EMA 20 and EMA 20 with EMA 50. Hourly compares the 15:15 close "
                 "to EMA 20 and its five-bar slope. Both comparisons must point the same way. "
                 "The final 15-minute stub is excluded. Special sessions may be unavailable.")
        st.write("Chaikin money flow (CMF) weights the close’s position within the range by volume over "
                 "20 sessions. Values from +0.10 suggest buying pressure, values at or below −0.10 suggest "
                 "selling pressure. They cannot identify institutional activity. Relative volume of 2× or higher "
                 "uses the preceding 20-day mean.")
    st.markdown("#### Sector strength")
    st.caption(f"{market['mapped']:,} of {market['count']:,} unique securities mapped · "+
               (", ".join(market["sources"]) or "No sector source available")+
               ". Relative strength is the sector median minus the universe median in percentage points. "
               "Groups under five securities have no rank. Classifications reflect the latest available directory.")
    if market['sectors']:
        sectors=pd.DataFrame(market['sectors'])
        sectors.columns=['Sector','ISINs','20-day (%)','Relative (pp)']
        st.dataframe(sectors.round(2),hide_index=True)
    else:
        st.info("Sector labels unavailable. Breadth and stock checks still work.")
    if not market['stocks']:
        return
    st.markdown('#### Explore listings')
    data=pd.DataFrame(market['stocks'])
    sector=st.selectbox("Sector",["All sectors",*sorted(data.sector.unique())])
    if sector!='All sectors':
        data=data[data.sector.eq(sector)]
    flags=st.multiselect("Filter this table",["Unusual volume","Buying pressure","Selling pressure",
                                               "Weekly and daily bullish"])
    if 'Unusual volume' in flags: data=data[data.volume.ge(2)]
    if 'Buying pressure' in flags: data=data[data.flow.ge(.1)]
    if 'Selling pressure' in flags: data=data[data.flow.le(-.1)]
    if 'Weekly and daily bullish' in flags: data=data[data.daily.eq("Bullish") & data.weekly.eq("Bullish")]
    if data.empty:
        st.info("No listings meet these filters.")
        return
    data=data.sort_values(['volume','ticker'],ascending=[False,True])
    ticker=st.selectbox("Choose a ticker",data.ticker.tolist())
    confirmation(market,ticker)
    view=data[['ticker','sector','ret','weekly','daily','volume','flow']].copy()
    view.columns=['Listing','Sector','20-day (%)','Weekly','Daily','Volume ×','CMF']
    st.dataframe(view,hide_index=True)


def trade_view(lab):
    journals=dict(lab['ledgers'])
    replay=lab.get('replay',{})
    previous="Version 1.4 replay"
    if replay.get('journal'):
        journals={previous:replay['journal'],**journals}
    elif replay.get('notice'):
        st.info(replay['notice'])
    label=st.selectbox("Test to inspect",list(journals))
    if label==previous:
        st.warning("Original replay for audit. Pre-upgrade results can omit the Tieramet share entitlement for BHAGYANGR on 8 Oct 2026.")
        original=replay['expected']
        st.write(f"Saved 1.4 rule · {replay['start']} to {replay['session']} · "
                 f"Original worst {_value(original.get('worst'),'+.2f',' R')} · {original['trades']:,} trades")
        if replay['same']:
            st.info("Replay totals match the saved summary. The original file held no individual trades, "
                    "so the listing below is a reconstruction.")
        else:
            st.warning("Replay differs from the original summary. Updated prices, history or membership may "
                       "differ. The original worst trade cannot be identified with certainty.")
        st.caption(" AND ".join(describe(replay['rule'])))
    else:
        st.caption(f"Final test · {lab['test_start']} through the report date. Only full outcome windows count.")
    record=journals[label]
    s=record['metrics']
    if not record['trades']:
        st.info("There are no completed trades for this method.")
        return
    a,b,c=st.columns(3)
    a.metric("Profit factor",_value(s['profit_factor']))
    b.metric("Max drawdown",_value(s['drawdown'],'.2f',' R'))
    c.metric("Worst trade",_value(s['worst'],'+.2f',' R'))
    st.caption(f"{s['trades']:,} paper trades · {s['mean']:+.3f} R per trade · "
               f"{s['breaches']:,} losses beyond 1 R · {s['targets']:,} targets · {s['stops']:,} stops · {s['timed']:,} time exits")
    df=pd.DataFrame(record['trades'],columns=COLUMNS).sort_values('Net R',kind='stable')
    worst=df.iloc[0]
    with st.container(border=True):
        st.markdown("**Lowest result · "+worst['Ticker']+"**")
        st.write(f"Signal {worst['Signal']} · Entry {worst['Entry date']} at ₹{worst['Entry']:,.2f} "
                 f"· Stop ₹{worst['Stop']:,.2f} · Target ₹{worst['Target']:,.2f}")
        st.write(f"{worst['Exit type']} exit on {worst['Exit date']} at ₹{worst['Exit']:,.2f} "
                 f"· Prior close ₹{worst['Prior close']:,.2f} · Exit day open ₹{worst['Exit open']:,.2f}")
        st.caption((worst['Flags'] or "No flag recorded")+" · Review against the original chart and corporate actions. "
                   "A marker alone cannot establish the cause of a loss.")
        from urllib.parse import quote
        symbol,suffix=worst['Ticker'].rsplit('.',1)
        venue='NSE' if suffix=='NS' else 'BSE'
        tv=quote(venue+':'+symbol,safe='')
        st.link_button("Check chart on TradingView",f"https://www.tradingview.com/chart/?symbol={tv}")
    with st.expander("Cumulative result and drawdown",expanded=True):
        curve=pd.DataFrame(s['curve'],columns=['Exit day','Cumulative R'])
        curve['Exit day']=pd.to_datetime(curve['Exit day'])
        st.line_chart(curve.set_index('Exit day'),height=180)
        st.caption("One unit of initial risk per trade. Drawdown uses cumulative net R at each exit day, "
                   "starting at zero. Simultaneous positions can overlap. This is a closed-trade calculation, "
                   "not a portfolio drawdown or a return in rupees. Profit factor divides positive net R by "
                   "absolute negative net R. A dash means no recorded losses.")
    st.markdown("#### Trade log")
    how=st.selectbox("Show",['All trades','Losses beyond 1 R','Opening gaps through stop',
                              'Corporate action markers','Targets','Stops','Time exits'])
    if how=='Losses beyond 1 R': df=df[df['Net R']< -1.000001]
    if how=='Opening gaps through stop': df=df[df.Flags.str.contains('Gap below stop')]
    if how=='Corporate action markers': df=df[df.Flags.str.contains('Split|Dividend')]
    if how in ('Targets','Stops','Time exits'):
        df=df[df['Exit type'].eq(how.split()[0].rstrip('s'))]
    query=st.text_input("Search ticker").strip().upper()
    if query: df=df[df.Ticker.str.contains(query,regex=False)]
    cols=['Ticker','Net R','Exit type','Exit date','Flags']+[k for k in COLUMNS if k not in ['Ticker','Net R','Exit type','Exit date','Flags']]
    st.caption(f"{len(df):,} trades shown · Worst first · Prices in ₹ · Display filters leave the performance totals unchanged.")
    st.dataframe(df[cols],hide_index=True)
    safe=df.copy()
    safe['Ticker']=safe.Ticker.str.replace(r"^([=+@-])",r"'\1",regex=True)
    st.download_button("Save filtered trades as CSV",safe.to_csv(index=False).encode('utf-8-sig'),
                       'paper_trades.csv','text/csv')
