"""Read-only paper results. No live order or credential fields."""
from urllib.parse import quote

import pandas as pd
import streamlit as st
from screeners.swing import levels
from screeners.first_green import PLAN
from services.disclosures import NONE

STUDY='https://www.man.com/insights/need-for-speed-trend-following'
def number(x,fmt='+.3f'):
    return '—' if x is None else format(x,fmt)

def explain(green):
    if green:
        st.write("Three red candles with successively lower closes and shrinking volume. "
                 "The first green candle closes above its own open. It can still close below the previous day.")
        st.caption("A reported buy or sale in NSE or BSE bulk or block data on any of the four days rules it out. "
                   "Unverified dates or identities cannot qualify. A clear result cannot establish who sold.")
    else:
        st.write("The 8-day exponential moving average (EMA) crosses above the 32-day EMA at the close. "
                 "The previous day must have EMA 8 at or below EMA 32.")
        st.caption("The crossover can trigger independently of volume contraction and deal reports. "
                   "The combined rule requires EMA 8 above EMA 32 on your first green setup, even if the crossover happened earlier.")
    with st.expander('Formula and trading assumptions'):
        st.code('EMA(n) = prior EMA + 2/(n + 1) × (close − prior EMA)\nTrend = EMA(8) − EMA(32)\nCrossover = prior Trend ≤ 0 and Trend > 0',language=None)
        st.write("Initialise with the first close and wait 96 prior bars. Restart after a recorded share adjustment. "
                 "The spans, stock filters and exits are our research choices.")
        st.markdown(f'[Man AHL research on moving average crossovers]({STUDY})')
        st.write("Use a closing price of at least ₹20 and a 20-session average of at least 50,000 shares. "
                 "Enter on the next open. Use a stop 1.5 times the 14-session mean true range below entry. "
                 "One R equals this distance plus 0.30% of entry for assumed costs.")
        st.write("Standard test • Take 2R net, exit at the stop, or close on day 10. "
                 "Trend exit • Keep the stop, remove the profit cap and exit at the next open after EMA 8 falls "
                 "to or below EMA 32, or close on day 63. Each model reserves its full window per listing.")
        st.caption("A gap below the stop fills at the open. A day touching both levels inside the range uses the stop first. "
                   "Only complete windows count. Stress doubles costs at fixed fills and R. "
                   "Exchange samples overlap. The calculations ignore dividends, portfolio limits and unobserved actions.")
        st.markdown('[NSE reports](https://www.nseindia.com/report-detail/display-bulk-and-block-deals) · '
                    '[BSE reports](https://www.bseindia.com/markets/equity/EQReports/bulknblockdeals.aspx) · '
                    '[Archive coverage](https://block.deal/coverage/)')
        st.caption("Historical disclosures can be corrected later. A match now does not confirm the original publication time. "
                   "The extra-day test waits one more session to enter.")

def display_table(table,green):
    pairs=([('reversal','First green'),('volume','+ Falling volume'),('clear','+ No reported deal'),
            ('combined','+ EMA 8 above 32'),('later','No deal • delayed open')] if green else
           [('all_cross','Cross • 10 days'),('ride','Cross • trend exit'),('formula','Cross • verified dates'),
            ('clear','First green • no deal'),('combined','First green + trend')])
    primary=table['clear' if green else 'all_cross']
    left,mid,right=st.columns(3)
    left.metric("Trades",f"{primary['trades']:,}")
    mid.metric("Mean R",number(primary['mean']))
    right.metric("Win rate",number(primary['win'],'.1f')+'%' if primary['trades'] else '—')
    st.caption('Completed trades • '+('Falling volume and no reported deal' if green else 'Crossover with a 10-session maximum'))
    rows=[]
    for k,name in pairs:
        r=table[k]
        rows.append([name,r['trades'],r['mean'],r['win'],r['factor'],r.get('stress'),r['worst'],r['dates']])
    st.dataframe(pd.DataFrame(rows,columns=['Test','Trades','Mean R','Win %','Profit factor','Stress R','Worst R','Dates']),hide_index=True)
    st.caption("Each row uses its own entry dates. Positive trades can be smaller than the target. "
               "A dash or blank means the statistic is unavailable.")
    if green:
        with st.expander('Did the deal check help?'):
            st.write("Keep the falling-volume entries fixed, then split them by disclosure status. "
                     "The normal filtered strategy may admit a different entry during the next ten sessions.")
            for label,key in [('No reported deal','matched'),('Deal reported','veto')]:
                r=table[key]
                st.write(f"{label} · {r['trades']:,} trades · {number(r['mean'])} R average")
    else:
        st.caption("Verified dates restrict the ten-day model to sessions with complete deal checks. "
                   "The two crossover exits use different holding windows and can select different trades.")

def inspect(rows,arm,ex,session):
    if not rows:
        st.info("No matching observations in the saved detail.")
        return
    cols=['signal','ticker','outcome','net','entry_day','entry','stop','target','exit_day','exit','stress','isin']
    if arm in ('clear','combined','audit'):
        cols[2:2]=['deal','detail','fall_pct','vol_change','up']
    else: cols+=['ema8','ema32']
    df=pd.DataFrame(rows).reindex(columns=cols)
    df['ticker']=df.ticker.str.replace(r'^([=+@-])',r"'\1",regex=True)
    df=df.rename(columns={'ticker':'Listing','signal':'Signal','net':'Net R','entry':'Entry ₹','outcome':'Outcome',
                          'vol_change':'Volume Δ %','fall_pct':'Fall %','stress':'Stress R','deal':'Deal check'})
    st.dataframe(df,hide_index=True)
    st.download_button("Save displayed rows as CSV",df.to_csv(index=False).encode('utf-8-sig'),
                       f"{ex}_{arm}_{session}.csv","text/csv")
    idx=st.selectbox("Inspect one setup",list(range(len(rows))),key=f'paper_{ex}_{arm}_{len(rows)}',
                     format_func=lambda i:rows[i]['signal']+' · '+rows[i]['ticker'])
    r=rows[idx]
    with st.container(border=True):
        st.write(f"**{r['ticker']}** · {r['signal']} · {r['isin']}")
        if r.get("outcome") == "Check session gap":
            st.warning("Price dates disagree with the session calendar. This example is excluded from the average.")
        elif r.get("outcome") == "Waiting for open":
            st.caption("The next open is missing from this saved report. This is a paper example only.")
        if arm in ('audit','clear','combined'):
            st.dataframe(pd.DataFrame(r['candles'],columns=['Day','Open ₹','Close ₹','Volume']),hide_index=True)
            st.write(r['deal']+' · '+(r['detail'] or 'Both exchanges checked'))
        st.caption(f"EMA 8 moved from {r['prev8']:,.3f} to {r['ema8']:,.3f} · "
                   f"EMA 32 moved from {r['prev32']:,.3f} to {r['ema32']:,.3f}")
        if arm!='audit':
            st.write(f"{r['outcome']} · Net R {number(r['net'])}")
            if r.get('entry') is not None:
                st.write(f"Open ₹{r['entry']:,.2f} · Stop ₹{r['stop']:,.2f} · "+
                         (f"Target ₹{r['target']:,.2f}" if r['target'] else "Trend exit"))
            elif r['outcome']=='Waiting for open':
                px=st.number_input("Assumed open for paper review (₹)",min_value=0.01,value=float(r['close']),step=.1,
                                   key=f"opening_{ex}_{arm}_{r['signal']}_{r['ticker']}")
                stop,target,risk=levels(px,r['atr'],PLAN)
                if stop>0:
                    st.write(f"Stop ₹{stop:,.2f} · Initial risk ₹{risk:,.2f} · "+
                             ('Trend exit' if arm=='ride' else f'Target ₹{target:,.2f}'))
                else:st.info("The calculated stop is below the allowed range.")
        tv=quote(ex+':'+r['ticker'].rsplit('.',1)[0],safe='')
        st.link_button('Review chart on TradingView','https://www.tradingview.com/chart/?symbol='+tv)

def compare_exits(exchanges):
    """Keep each exchange's paired sample separate from the standalone results."""
    with st.expander("Compare exits on the same entries", expanded=True):
        st.caption("Both exits use the same entry dates within each exchange. "
                   "Means are per paper trade after assumed costs. One R is the planned risk.")
        for venue in ("NSE", "BSE"):
            table = exchanges.get(venue, {}).get("table", {})
            short, long = table.get("pair10"), table.get("pair63")
            with st.container(border=True):
                if not short or not long:
                    st.warning(f"{venue} · This report lacks the paired results. Check the next scheduled scan.")
                    continue
                if short["trades"] != long["trades"]:
                    st.warning(f"{venue} · Entry counts differ. Comparison withheld.")
                    continue
                count = short["trades"]
                st.markdown(f"**{venue}** · {count:,} matched entries")
                if not count:
                    st.caption("No entries with both exits completed.")
                    continue
                st.write(f"Ten-day mean {number(short['mean'])} R")
                st.write(f"Trend exit mean {number(long['mean'])} R")
        st.caption("The standalone ten-day test can enter more often. NSE and BSE can include the same stock.")


def show(doc,mode):
    from services.report_view import STUDIES
    if mode not in STUDIES:
        st.error("This page cannot display that report. Refresh the app and select a study.")
        return
    research=doc.get('comparisons',{})
    if not research:
        st.info('This report predates the new studies. Run After close once after installing version 1.7.')
        return
    if research.get('error'):
        st.warning(research['error'])
        return
    green=mode=='First green'
    session=doc['session']
    st.caption("Paper research only · No orders or automatic strategy changes")
    if not green:
        st.markdown("#### EMA 8 / 32 crossover")
        compare_exits(research['exchanges'])
        st.caption("The paired test needs 63 complete sessions and reserves each listing for that period. "
                   "The independent ten-day test can use more recent and repeated entries. "
                   "See Multi-factor test for date gaps and the effect of the largest winners.")
        st.markdown("#### Exchange details")
    ex=st.radio("Exchange",['NSE','BSE'],horizontal=True,key='study_venue')
    z=research['exchanges'][ex]
    st.caption(f"{z['checked']:,} histories checked · {z['errors']:,} errors · Signal dates from {research['start']}")
    for note in research['issues']:st.warning(note)
    if green:
        checked=research['checked']
        st.caption(f"Last verified archive date · {checked or 'Unavailable'} · {z['unverified']:,} unverified setups")
        if not checked or checked<session:
            st.warning("The archive has yet to verify the saved session. First green signals for that day stay unverified unless a deal is already known.")
        if research['missing']:st.caption('Missing archive months · '+', '.join(research['missing']))
    explain(green)
    st.markdown('#### Test results')
    display_table(z['table'],green)
    st.markdown('#### Paper history')
    if green:
        arm=st.selectbox('View',['clear','combined','audit'],format_func={'clear':'First green + no reported deal',
            'combined':'First green + no reported deal + trend','audit':'Excluded or unverified setups'}.get)
        if arm=='audit':
            rows=[dict(r,entry_day=None,entry=None,stop=None,target=None,exit_day=None,exit=None,net=None,stress=None,
                       outcome='Skipped' if r['deal']!=NONE else 'Reserved window') for r in z['log'] if not r['clear']]
        else:rows=[r for r in z['log'] if r[arm]]
        count=z['total']
        saved=len(z['log'])
    else:
        arm=st.selectbox('View',['formula','ride'],format_func={'formula':'Crossover • 10 sessions','ride':'Crossover • trend exit'}.get)
        rows=[dict(r,**r['ride']) if arm=='ride' else r for r in z['crosses'] if r[arm]]
        count=z['total_cross']
        saved=len(z['crosses'])
    current=[r for r in rows if r['signal']==session]
    st.caption(f"{len(current)} rows on {session}. Detail covers the newest {saved:,} of {count:,} observations before view filters. Totals use all dates.")
    only=st.checkbox("Saved session only",key='today_'+arm)
    inspect(current if only else rows,arm,ex,session)
    st.caption("Backtests use available histories and revised public data. Overnight gaps, trading halts and missing data can affect outcomes. Results are hypothetical.")
