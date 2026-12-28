"""An independent paper study inside the report lock."""
from urllib.parse import quote
import pandas as pd
import streamlit as st
from screeners.fund_swing import forward_review
from screeners.swing import CONFIG,levels
from services.fund_data import PANEL

def fmt(v,spec='.2f'):
    return '—' if v is None else format(v,spec)

def show_log(log,key):
    cols=['ticker','signal','state','net','entry_date','entry','stop','target','exit_date','exit','month','adds','trims','gap_below_stop','isin']
    if not log:
        st.caption("No signals recorded.")
        return
    trades=pd.DataFrame(log).reindex(columns=cols).sort_values('signal',ascending=False)
    trades['ticker']=trades.ticker.str.replace(r'^([=+@-])',r"'\1",regex=True)
    trades.columns=['Listing','Signal','Outcome','Net R','Entry day','Entry ₹','Stop ₹','Target ₹','Exit day','Exit ₹',
                    'Fund month','Adding','Trimming','Gap below stop','ISIN']
    st.dataframe(trades.round(4),hide_index=True)
    st.download_button('Download '+key+' CSV',trades.to_csv(index=False).encode('utf-8-sig'),
                       'fund_'+key+'.csv','text/csv',key='fund-download-'+key)

def forward(doc):
    recent=[x for x in doc.get('forward',[]) if x['scope']==doc['scope_id']]
    log=[dict(t,month=r['month']) for r in recent for t in r['signals']]
    audit=forward_review(log)
    s=audit["metrics"]
    st.markdown('#### Forward paper record')
    st.caption("First observation on each eligible scan day, retained separately from the reconstructed history. "
               "No backfill for missed sessions. Up to 365 session and scope records are stored.")
    if doc.get('fund',{}).get('forward_warning'):
        st.warning('This run could not update the forward record.')
    st.write('Ready for manual research review' if audit['passed'] else 'Still collecting evidence · paper only')
    with st.expander('Forward review checks'):
        for name,ok in audit['checks']:
            st.write(('Met · ' if ok else 'Pending · ')+name)
        st.caption("Each half needs five completed outcomes. The review uses the retained log. "
                   "These practical minimums cannot establish profitability. Passing never enables trading.")
    if not recent:
        st.info("Forward logging begins on a successful same-day scan. A weekend replay does not create a new signal.")
        return
    st.write(f"{len(recent)} observed sessions since {recent[0]['session']} · {len(log)} signals · "
             f"{s['trades']} completed · Mean R {fmt(s['mean'],'+.3f')}")
    show_log(log,'forward')

def method():
    with st.expander("How a stock qualifies"):
        st.write("1. Compare two consecutive complete month-ends. Each house has one vote across its tracked "
                 "schemes. An existing position must grow at least 5% in shares and 0.05 percentage points in "
                 "average portfolio weight. Trims use the reverse thresholds. At least two houses must add, "
                 "and more must add than trim. New positions do not count as adds.")
        st.write("2. Require 253 bars, ₹20 close, 50,000 shares in average daily volume and ₹5 crore median "
                 "daily traded value estimated from closing price over 20 sessions. Close must exceed EMA 50 "
                 "and EMA 50 must exceed EMA 200.")
        st.write("3. Average the returns from 126 and 252 sessions ago to 21 sessions ago. Divide by annualised "
                 "volatility over the older 231 daily returns. Require a positive score. This is a ranking measure.")
        st.write("4. The close must exceed EMA 20 and the previous high, with volume at least the previous "
                 "20-session average. Rank matches by adds, then fewer trims, then momentum. Reserve ten bars per filled ISIN.")
        st.write("5. Simulate the next available open within half an ATR of the close. Use a 1.5 ATR stop, a 2R "
                 "net target and a ten-bar time limit. A gap can exceed the intended risk. ATR uses 14 bars. "
                 "The base round-trip cost is 0.30% of entry. One R includes this cost and the stop distance.")
        st.caption("End-of-month share changes can reflect subscriptions, redemptions and corporate actions. "
                   "They do not tell us a manager's intent or trade date. Short futures exposures are outside this study.")
        st.markdown("[MFPRO data notes](https://blog.tigzig.com/mfpro/composition-methodology) · "
                    "[Nifty momentum methodology](https://www.niftyindices.com/indices/equity/strategy-indices/nifty200-momentum-30)")
        st.caption("Tracked houses · "+' · '.join(PANEL))

def monitor(r):
    st.markdown("#### Fund matches")
    st.caption("Each stock below met the monthly rule. The daily column explains which price checks are still missing.")
    rows=r['rows']
    if not rows:
        st.info("No same-session rows for the required monthly comparison.")
        return
    df=pd.DataFrame([{'Listing':x['ticker'],'Adding':x['added'],'Trimming':x['trimmed'],'Daily':x['why'],
                      'Close ₹':x['close'],'Momentum':x['score'],'Volume ×':x['relvol']} for x in rows])
    st.dataframe(df.round(2),hide_index=True)
    ticker=st.selectbox('Inspect fund changes',df.Listing.tolist())
    row=next(x for x in rows if x['ticker']==ticker)
    with st.container(border=True):
        st.markdown("**"+ticker+" · "+row['name']+"**")
        st.write("Daily check · "+row['why'])
        st.caption(f"Momentum {fmt(row['score'])} · 6-month leg {fmt(row['ret6'])}% · "
                   f"12-month leg {fmt(row['ret12'])}% · Relative volume {fmt(row['relvol'])}×")
        view=pd.DataFrame(row['detail'])[['house','vote','prior','shares','weight','change']]
        view.columns=['House','Vote','Previous shares','Latest shares','Mean weight %','Change (pp)']
        st.dataframe(view.round(4),hide_index=True)
        st.caption('Quantities are totals across the selected schemes. Weights average those schemes equally, including zeros.')
        symbol,suffix=ticker.rsplit('.',1)
        tv=quote(('NSE' if suffix=='NS' else 'BSE')+':'+symbol,safe='')
        st.link_button('Review chart on TradingView','https://www.tradingview.com/chart/?symbol='+tv)
        if row['why']=='Signal' and not r['diagnostics']:
            c,a=row['close'],row['atr']
            lo,hi=c-a*CONFIG['max_gap_atr'],c+a*CONFIG['max_gap_atr']
            st.write(f"Paper fill range ₹{lo:,.2f} to ₹{hi:,.2f}")
            value=st.number_input('Hypothetical opening price (₹)',min_value=.01,value=round(c,2),step=.05,key='fund_entry_'+ticker+r['month']+str(c))
            if lo<=value<=hi:
                stop,target,risk=levels(value,a,CONFIG)
                st.write(f"Paper stop ₹{stop:,.2f} · Target ₹{target:,.2f} · Planned risk ₹{risk:,.2f} per share")
            else:
                st.info("Outside the permitted range. The simulator skips this opening price.")

def test_panel(r):
    st.markdown("#### Historical test")
    st.caption("Retrospective study using a fixed sample of schemes. Filing dates are approximated with a delay. "
               "The archive may contain revisions. Results are per completed trade and allow overlapping holdings.")
    versions=[('20 days · 0.30%',r['metrics']),('20 days · 0.60%',r['stress']),
              ('30 days · 0.30%',r['lag30']),('30 days · 0.60%',r['lag30stress'])]
    table=[{'Lag · cost':k,'Trades':s['trades'],'Mean R':s['mean'],'Profit factor':s['factor'],
            'Positive %':s['win'],'Worst R':s['worst'],'Dates':s['dates'],'ISINs':s['shares']} for k,s in versions]
    st.dataframe(pd.DataFrame(table).round(4),hide_index=True)
    st.caption("The higher cost scenario deducts another 0.30% of entry at the same fills, using the original risk unit. "
               "A longer lag shifts the date that each fund comparison becomes eligible.")
    if 'lag30controls' in r:
        with st.expander("Do we need both filters?",expanded=True):
            checks=[]
            for key,name in [('first_liquid','Fund change only'),('price_after_first','Price after first match'),
                             ('combined','Both filters')]:
                row={'Method':name}
                for lag,stats,base_case in [(20,r['controls'],r['metrics']),(30,r['lag30controls'],r['lag30'])]:
                    m=base_case if key=='combined' else stats[key]
                    row[str(lag)+'d trades']=m['trades']
                    row[str(lag)+'d mean R']=m['mean']
                checks.append(row)
            st.dataframe(pd.DataFrame(checks),hide_index=True)
            st.caption("Fund change only takes the first liquid opportunity per stock and matching month. "
                       "Price after first match keeps a previously qualifying stock eligible in later comparable months. "
                       "Both filters requires a current fund match and a daily price trigger. Each uses the same opening "
                       "gap, exit and 0.30% cost rules. Different holdings and dates limit the comparison.")
    base,hard=r['metrics'],r['lag30stress']
    if base['trades']<40:
        st.warning("Fewer than 40 completed trades. The sample is too small for the existing research checks.")
    if hard['mean'] is not None and hard['mean']<=0:
        st.warning("The strategy lost money with slower disclosures and higher costs.")
    if r['monthly']:
        peak=max((m for m in r['monthly'] if m['trades']),key=lambda m:m['total'],default=None)
        if peak and base['trades']>peak['trades'] and peak['total']>0:
            st.write(f"Without the best fund month ({peak['month']}), total paper R changes from "
                     f"{base['total']:+.2f} to {base['total']-peak['total']:+.2f}.")
        with st.expander("Monthly comparisons"):
            table=pd.DataFrame(r['monthly'])[['month','eligible_from','matches','priced','signals','trades','mean','total']]
            table.columns=['Month-end','Usable from','Fund matches','Enough history','Signals','Trades','Mean R','Total R']
            st.dataframe(table,hide_index=True)
            st.caption("Month means the portfolio month used for the signal. The trade can occur in a later month.")
    with st.expander("Historical signals and fills"):
        show_log(r['log'],'history')

def show(doc):
    r=doc.get('fund')
    st.caption("NSE + BSE · Long-only cash shares · Experimental paper strategy · Orders disabled")
    if not r:
        st.info("This saved scan predates Version 1.6. Run After close with configured selected or wait for a new session.")
        return
    if r.get('error'):
        st.warning(r['error'])
        forward(doc)
        return
    st.markdown(f"**{r['prior']} → {r['month']}** · {r['schemes']} schemes · {r['houses']} fund houses")
    st.caption(f"Source file through {r['latest']} · File ID {r['source']} · 20 calendar days of reporting delay")
    if r.get('rejected'):
        st.warning(f"{len(r['rejected'])} incomplete or invalid fund months excluded.")
    for issue in r['diagnostics']:st.warning(issue)
    num=sum(x['why']=='Signal' for x in r['rows'])
    a,b,c=st.columns(3)
    a.metric("Monthly matches",r['expected'])
    b.metric("With prices",len(r['rows']))
    c.metric("Paper signals","On hold" if r['diagnostics'] else num)
    if not num and not r['diagnostics']:
        st.info("No daily trigger this session. The monitored names remain available below.")
    st.caption(f"Historical coverage · {r['covered']} of {r['universe']} distinct monthly matches had sufficient price history "
               "during at least one eligible month. The current directory can omit delisted securities.")
    method()
    monitor(r)
    forward(doc)
    test_panel(r)
