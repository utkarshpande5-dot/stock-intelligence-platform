"""Small-screen inspection of daily quality checks and frozen research rules."""
from pathlib import Path
import json
import pandas as pd
import streamlit as st
from screeners.events import EVENTS
from screeners.regime import LABELS

def score(v):
    return '—' if v is None else f'{v:+.4f}R'

def price(v):
    return '—' if v is None else f'₹{v:,.2f}'

def table(rows):
    st.dataframe(pd.DataFrame(rows), hide_index=True)

def compare(data):
    a,b = data['before'], data['kept']
    with st.container(border=True):
        st.markdown('**Trend exit · mean per paper trade after costs**')
        st.write(f"All known market conditions · **{score(a['mean'])}** · {a['n']:,} trades")
        st.write(f"Skip bearish days · **{score(b['mean'])}** · {b['n']:,} trades")
        if a['n'] and b['n']:
            st.caption(f"Change in average {score(b['mean']-a['mean'])} · {a['n']-b['n']:,} entries skipped")
            if a['n']==b['n']:
                st.info('No bearish entries in this sample. Both results use the same trades.')
            elif b['mean'] <= 0:
                st.warning('Avoiding bearish days still left an average loss after costs.')
            elif b['mean'] <= a['mean']:
                st.info('The average did not improve when bearish days were skipped.')
            elif b['stress'] <= 0 or (b['trimmed'] is not None and b['trimmed'] <= 0):
                st.warning('The positive average did not survive all available sensitivity checks.')
        else:
            st.info('Too few completed trades to compare both groups.')
    unknown = data['groups']['Unknown']['n']
    if unknown:
        st.caption(f"{unknown:,} unclassified entries excluded from both averages.")
    if a['mean'] is not None and a['mean']>0 and a['trimmed'] is not None and a['trimmed']<=0:
        st.warning(f"Without the best 1% of trades the all-conditions mean falls to {score(a['trimmed'])}.")
    st.markdown('**Conditions on the signal date**')
    table([{'Market': k, 'Trades': g['n'], 'Trend': score(g['mean']), '10-day':score(g['short'])}
           for k in LABELS if (g:=data['groups'][k])['n'] or k!='Unknown'])
    with st.expander('Risk and sensitivity'):
        for title,s in [('All known conditions',a),('Skip bearish days',b)]:
            if s['n']:
                st.markdown(f"**{title}** · {s['dates']} dates · {s['stocks']} securities")
                pf = '—' if s['factor'] is None else f"{s['factor']:.2f}"
                st.write(f"Profit factor {pf} · Positive {s['win']:.1f}% · Median {score(s['median'])} · Worst {score(s['worst'])}")
                st.write(f"Double costs {score(s['stress'])} · Without top 1% {score(s['trimmed'])}")
        st.caption('Stress doubles assumed charges at the original fills and original risk. Removing the best 1% requires 100 trades. A dash means unavailable.')
    if data.get('periods'):
        st.markdown('**Results by signal period**')
        table([{'Period':r['period'],'All':r['n'],'All R':score(r['base']),
                'Kept':r['kept'],'Kept R':score(r['trend']),'10-day':score(r['short']),
                '2× costs':score(r['stress'])} for r in data['periods']])
        st.caption('All and Kept use the trend exit. The last two columns use kept entries. First and last periods can be partial. Scroll across for all columns.')

def quality(report, venue):
    sources=[r for r in report.get('sources',[]) if r['venue']==venue]
    if sources:
        st.markdown('**Special sessions in the saved scan**')
        for r in sources:
            unresolved=sum(r.get(k,0) for k in ('basis','unmatched','identity'))
            st.write(f"[{r['day']}]({r['url']}) · **{r.get('restored',0):,} restored** · {r.get('present',0):,} already present · {unresolved:,} unresolved")
            if r.get('unavailable'):
                st.warning('Exchange file unavailable. Missing prices were left blank.')
            if unresolved:
                st.caption(f"No unique quote {r.get('unmatched',0):,} · Identity mismatch {r.get('identity',0):,} · Prior close or date mismatch {r.get('basis',0):,}")
        st.caption('Counts cover histories spanning each date. A listing may have been suspended. Unresolved prices stay blank.')

def case_review():
    with st.expander('Vedanta review · reconstructed −10.5349R result'):
        st.markdown('**VEDL.NS · independent reconstruction**')
        st.write('The 7 April 2026 signal produced an 8 April opening fill of ₹734.00 and a stop at ₹693.80. The share closed at ₹773.60 on 29 April and opened at ₹289.50 on 30 April.')
        st.write('The parent share was repriced in a demerger. A parent-only calculation omits the other shares due to holders. The paper test sets aside any window spanning this event and restarts its indicators.')
        st.caption('The reconstructed price-only loss matches the earlier displayed value. This is separate from the private trade log. Unknown large losses remain in the test.')
        st.markdown(f"[NSE circular]({EVENTS['INE205A01025'][2]}) · [Company disclosure](https://www.vedantalimited.com/public/uploads/19057/VEDLSEIntimationRecordDate20April2026signed.pdf)")

def show(doc):
    st.caption('Cash equities · Paper research · No orders')
    venue=st.radio('Exchange',['NSE','BSE'], horizontal=True,key='regime_venue')
    report=doc.get('regime') or {}
    available=bool(report.get('exchanges'))
    if report.get('error'):
        st.warning(report['error'])
    if not available:
        st.info('The independent replay is ready. Your first successful 1.9 After close scan adds the saved results and repair counts.')
    choices=(['Saved scan','Forward test'] if available else [])+['One-year replay','Longer replay']
    if venue=='NSE':
        choices.append('Earlier NSE check')
    mode=st.selectbox('Study',choices,key='regime_study_'+venue)
    is_live=mode in ('Saved scan','Forward test')
    if is_live:
        rec=report['exchanges'][venue]
        for reason in report['issues']:
            st.warning(reason)
        if rec.get('error'):
            st.warning(rec['error'])
            return
        quality(report,venue)
        if mode=='Forward test':
            z=rec['forward']
            st.markdown('#### New signals only')
            st.write('This tracks filtered signals recorded at the close on qualifying scheduled directory scans. The original market label stays fixed. Manual reruns cannot add historical signals.')
            st.write(f"{z['count']:,} signals recorded")
            st.caption(' · '.join(f'{k} {v:,}' for k,v in z['states'].items()))
            if z['result']['before']['n']:
                compare(z['result'])
            else:
                st.info('No completed prospective pairs yet. Each needs 63 later trading sessions.')
            records=[x for x in reversed(report.get('log',[])) if x['venue']==venue and x['scope']==doc.get('scope_id')]
            if records:
                with st.expander('Inspect recorded signals'):
                    table([{'Signal':r['signal'],'Listing':r['ticker'],'Market':r['regime'],
                            'Status':r['status'],'Trend':score(r.get('long')),'10-day':score(r.get('short'))}
                           for r in records[:250]])
                    st.caption('Newest 250 signals at most. All retained signals count in the totals.')
            st.caption('The log retains 410 calendar days. Revised inputs, missing or unmatched signals and corporate events remain separate. Only signals matched on a later scan can be scored.')
            return
        st.caption(f"Rolling year ending {doc['session']} · Encrypted after-close scan")
    else:
        path=Path(__file__).with_name('regime_archive.json')
        try:
            archive=json.loads(path.read_text(encoding='utf-8'))[venue]
            rec=archive[{'Longer replay':'History','Earlier NSE check':'Earlier','One-year replay':'One year'}[mode]]
        except (OSError,ValueError,KeyError):
            st.warning('Replay unavailable. Check that the update includes the archive.')
            return
        st.markdown(f"**Independent replay · prices through {rec['session']}**")
        if mode=='Earlier NSE check':
            st.caption('The same thresholds were tested on older NSE data after the rule was fixed. The forward test is separate.')
        st.caption('Uses exchange history and a different stock universe. The banner above describes the saved scan. These two samples can overlap.')
        if venue=='BSE':
            st.caption('BSE history starts in July 2024. Usable signals start later after the 253-close warm-up.')
    now=rec['current']
    if now['regime']!='Unknown':
        st.write(f"**{now['regime']}** at the final close · {now['pct']:.1f}% of {now['names']:,} eligible listings above their 200-session average.")
    else:
        st.write('Market condition unavailable at the final close.')
    condition=st.radio('Entry rule',['EMA + three filters','EMA crossover'],horizontal=True,key='regime_entry')
    data=rec['filtered' if condition.startswith('EMA +') else 'all']
    g=data['before']
    if g['n']:
        st.caption(f"Scored signals from {g['first']} through {g['last']} · {g['dates']:,} dates · {g['stocks']:,} securities")
    compare(data)
    if mode=='One-year replay' and condition.startswith('EMA +'):
        with st.expander('What changed when the two Sundays were missing?',expanded=True):
            gap=archive['Gap test']
            a=gap['summary']
            st.write(f"Without the two sessions · {a['n']:,} trades · {score(a['mean'])}")
            st.write(f"With both sessions · {g['n']:,} trades · {score(g['mean'])}")
            st.caption('Same archive and fixed filters, all market conditions. The first run removes prices for 1 February and 8 November 2026 but keeps the dates on the calendar. Missing prices can change indicators and exclude whole trades. Both runs use the Vedanta correction. These are independent of the private scan.')
    st.caption(f"Across all reserved entries, {rec['flagged']:,} windows crossed recorded corporate actions and {rec['gaps']:,} were flagged for date gaps.")
    if rec['worst']:
        with st.expander('Inspect largest losses · three-filter entries'):
            for t in rec['worst']:
                st.markdown(f"**{t['ticker']}** · {score(t['long'])} · {t['exit']}")
                st.write(f"Signal {t['signal']} · Entry {t['day']} at {price(t['entry'])} · Stop {price(t['stop'])}")
                st.caption(f"Exit {t['out']} at {price(t['exit_price'])} · Previous close {price(t['prev_close'])} · Exit-day open {price(t['open_out'])}")
                if t.get('dividend'):
                    st.warning(f"Recorded dividend of {price(t['dividend'])} on the exit ex-date. The price-only result omits the cash entitlement.")
    case_review()
    with st.expander('Rules and data limits'):
        st.write('On each exchange, count shares closing at ₹20 or more with 20-session average volume of at least 50,000. Require 200 usable closes. At least 60% above their 200-session simple average means bullish. At most 40% means bearish. Otherwise the market is sideways. Fewer than 50 stocks means unknown.')
        st.write('Compare the same EMA 8/32 schedule with and without bearish signals. The three filters require a volatility-adjusted momentum score of at least 0.5, close above the 200-session average and volume at or above its prior 20-session average. Both choices require calculable factors.')
        st.write('Next open entry. Risk is 1.5 ATR plus assumed costs of 0.30% of entry. The trend exit uses the next open after a downward cross or day 63. The ten-day exit uses a net 2R target. Both keep the stop. Gaps can lose more than 1R. Only complete pairs count.')
        st.write('The replays use fixed rules and historical data already available during development. A skipped trade leaves its original 63-session reservation in place. Results are per trade. Dividends, finite capital and portfolio constraints are omitted.')
        st.caption('Recorded corporate events are incomplete, especially after October 2026. The two exchanges may include the same stocks. The installed 1.8 replay stays unchanged under Multi-factor test.')
        st.markdown('[Historical data](https://huggingface.co/datasets/tejhq/indian-markets) · [NSE reports](https://www.nseindia.com/all-reports) · [BSE reports](https://www.bseindia.com/markets/MarketInfo/BhavCopy.aspx)')
