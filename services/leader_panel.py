"""Tablet and desktop views for historical and prospective cash portfolios."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from io import StringIO
import json
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import streamlit as st

from screeners.leaders import FEATURES, PRIOR, levels
from screeners.portfolio import CAPITAL
from services.leader_scan import RANKS


def percent(n):
    if n is None:
        return '—'
    value=Decimal(str(n)).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
    return f'{value:+.2f}%'


def cards(*entries):
    cols=st.columns(len(entries))
    for col,(label,number) in zip(cols,entries):
        with col.container(border=True):
            st.caption(label)
            st.markdown('### '+number)


def rules():
    with st.expander('Entry, risk and ranking rules'):
        st.markdown('''**1  ·  Start with liquid shares**  
Use the 500 highest median traded values on each exchange after price and liquidity checks. Require 253 consecutive closes, a price of ₹20 or more, 20-day average volume of 50,000 or more and median daily value of at least ₹5 crore.

**2  ·  Rank at Friday’s close**  
Over 40% of the universe must be above its 200-session average. Each candidate must close above its 50- and 200-session averages, show positive momentum and beat the median 63-session return. Skip shares with a zero daily range in the past 20 sessions. A Friday holiday skips that week.

**3  ·  Simulate the next open**  
Use the top 20 eligible ranks to fill up to ten free slots. Skip an opening gap beyond ±5%. Each paper position uses at most 10% of equity and risks at most 1% at its planned stop, including estimated costs. No leverage or same-open recycling of sale proceeds.

**4  ·  Manage exits**  
For 2R models, the stop distance is 3 × 14-session average true range, limited to 6–15% of the signal close. The target aims for twice the initial planned risk after costs. Exit any remainder at the 63rd session close. Gaps can exceed the risk budget. If both levels trade on a regular bar and the open resolves neither, the stop takes priority.''')
        st.caption('Trail comparisons keep the initial stop, then raise it to at least 85% of the highest holding-period close for the following day. They have no fixed target and a 126-session limit.')
        st.markdown('**Momentum 2R** ranks the average of six- and twelve-month price returns divided by annualised volatility of daily log returns. Liquidity ranks by median daily traded value.')
        st.caption('The momentum inputs draw on the public Nifty200 Momentum 30 methodology. This portfolio uses its own universe, position sizing and exits.')
        st.markdown('**Adaptive 2R** blends 75% of the fixed score percentile with 25% of a learned percentile. The regression learns from up to 52 Fridays whose next-open to day-20 outcomes are available. Before 20 such Fridays it uses the fixed ranking alone.')
        st.dataframe(pd.DataFrame({'Fixed inputs':FEATURES,'Weight':[f'{w:.0%}' for w in PRIOR]}),hide_index=True)
        st.caption('Peer strength uses past price co-movement. Current sector labels are shown separately. Breakout confirmation improves the fixed score. It is optional for the momentum rule.')


def account_curve(series):
    df=pd.DataFrame(series)
    df.index=pd.to_datetime(df.index)
    df=df.sort_index()
    st.line_chart(df/100000,height=258,color=['#24b778','#7498dd'][:len(series)],y_label='₹ lakh')


def tests():
    st.subheader('Portfolio tests')
    st.caption('Historical simulation  /  ₹10 lakh per account  /  No orders')
    try:
        studies=json.loads(Path(__file__).with_name('leader_archive.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):
        st.error('The portfolio archive is unavailable. Check the version 2.0 installation.')
        return
    study=st.radio('Sample',list(studies),horizontal=True)
    data=studies[study]
    table=data['results']
    b=data['benchmark']
    model=st.selectbox('Portfolio',list(table),index=list(table).index('Momentum 2R'))
    a=table[model]
    st.caption(f"{a['first']} to {a['last']}  ·  {a['trades']:,} paper trades  ·  0.25% per side")
    recent=study.endswith('recent')
    metric,label,stress=('total','Total return','stress_total') if recent else ('cagr','Annualised','stress')
    cards((label,percent(a[metric])),('Max drawdown',percent(a['drawdown'])),('Double costs',percent(a[stress])))
    st.markdown(f"**₹10 lakh → ₹{a['final']/1e5:.2f} lakh**  ·  {percent(a['total'])} total  ·  {a['win']:.1f}% profitable trades")
    st.caption(f"{b['name']} price index  ·  {percent(b[metric])} {label.lower()}  ·  {percent(b['drawdown'])} maximum drawdown")
    if recent:
        st.info('This separate, short replay starts from the 30 October close. Entries begin in November. It includes the 8 November session and closes all remaining positions on 29 December. Returns cover the period only.')
    if a[stress]<=0:
        st.warning('At double costs the portfolio lost money. Keep it in paper testing.')
    elif a[stress]<=b[metric]:
        st.warning('At double costs this portfolio lagged the price index. Keep it in paper testing.')
    else:
        st.info('Historical results can change with costs, market conditions and data revisions. Paper testing only.')
    if study.startswith('BSE'):
        st.caption('This shorter window can include the same companies as NSE. Treat it as a cross-check.')
    st.markdown('#### Account value at month end')
    account_curve({model:a['monthly'],b['name']:b['monthly']})
    st.caption(f"The index starts on {b['first']}. {b['missing']} sessions lack an index quote. Drawdown uses available daily closes. The price index omits dividends.")
    if not recent:
        st.markdown('#### Year by year')
        st.dataframe(pd.DataFrame([{'Year':yr,model:percent(v),b['name']:percent(b['annual'].get(yr))}
                                   for yr,v in a['annual'].items()]),hide_index=True)
        st.caption('First and last years may be partial. Returns include the effect of idle cash.')
        with st.expander('What if the start date changed?'):
            months=pd.DataFrame({model:a['monthly'],b['name']:b['monthly']}).sort_index()
            rolling=(100*(months/months.shift(12)-1)).dropna()
            if not rolling.empty:
                st.write(f"Profitable in {(rolling[model]>0).sum()} of {len(rolling)} rolling 12-month windows. "
                         f"Ahead of the index in {(rolling[model]>rolling[b['name']]).sum()}.")
                st.write(f"Worst 12 months {percent(rolling[model].min())}  ·  Best {percent(rolling[model].max())}")
                st.caption('Measured between month-end account values with positions carried forward. Overlapping periods share most of their data.')
    st.markdown('#### Compare all models')
    st.caption('Each model has its own cash and trades. Momentum 2R was selected for follow-up after reviewing the results. The 2021–October 2026 comparison informed that choice. The two recent replays were run afterwards.')
    st.dataframe(pd.DataFrame([{'Model':k,label:percent(v[metric]),'Drawdown':percent(v['drawdown']),
                   '2× costs':percent(v[stress]),'Trades':v['trades'],'Win %':round(v['win'],1)}
                  for k,v in table.items()]),hide_index=True)
    rules()
    with st.expander('Risk, costs and corporate actions'):
        st.write(f"Average exposure {a['exposure']:.1f}%  ·  Estimated charges ₹{a['costs']:,.0f}  ·  Profit factor {a['profit_factor']}")
        st.write(f"Mean {a['mean_r']:+.3f}R  ·  Worst {a['worst']:+.3f}R")
        if a['without_top'] is not None:
            st.write(f"Excluding the best 1% by R, the remaining trades averaged {a['without_top']:+.3f}R.")
        st.caption('R is planned rupee risk per trade. Double costs reruns the portfolio at 0.50% each way with the original stop and target formula.')
        if recent:
            st.caption('Daily exchange files extend the data beyond the event archive. Large price and identity changes restart eligibility. Held quotes may still omit corporate entitlements.')
        else:
            st.write(f"Event review  ·  {a['notice_exits']} early exits  ·  {percent(a['notice_cagr'])} annualised")
            st.caption('The original test keeps share price drops on demergers and may write off suspended shares. It omits replacement holdings. An additional check exits before three previously announced events involving STAR, VEDL and JSLHISAR. These events were identified after reviewing the ledger. Neither calculation fully values all entitlements.')
        st.write(' · '.join(f'{k} {n}' for k,n in a['reasons'].items()))
        st.caption('  ·  '.join(f'{k} {n}' for k,n in a['counts'].items()))
    with st.expander('Paper trade ledger'):
        csv=data['ledger'][model]
        st.download_button('Save all paper trades',csv,file_name=(study+' '+model).replace(' ','_')+'.csv',mime='text/csv')
        trades=pd.read_csv(StringIO(csv),keep_default_na=False)
        st.dataframe(trades[['symbol','entry_day','exit_day','net_r','pnl','reason','cost','entry','exit','qty','initial_stop','initial_target','planned_risk','signal_close','adjustment','income','signal']].iloc[::-1],hide_index=True)
    st.caption('Historical bars and events from TejHQ through 30 October 2026. Later bars from NSE and BSE. Index closes from Yahoo Finance. Splits and bonuses are adjusted when identified. Ordinary dividends and personal taxes are excluded. Locked days, partial fills, missing securities, corporate actions and data revisions can change results.')
    st.markdown('[Price archive](https://huggingface.co/datasets/tejhq/indian-markets)  ·  [Research notes](https://github.com/utkarshpande5-dot/stock-intelligence-platform/blob/main/RESEARCH20.md)')


def forward(journal,venue,session):
    book=journal.get(venue)
    if not book:
        st.info('No forward results yet. The first usable scheduled directory scan starts two separate paper accounts per exchange. Manual runs only preview rankings.')
        return
    if book['date']!=session:
        st.warning(f"The last saved accounts are from {book['date']}. No pending actions have been inferred from the newer report.")
    st.caption(f"Through {book['date']}  ·  Scheduled scans only  ·  No historical test trades imported")
    st.dataframe(pd.DataFrame([{'Model':label,'Equity (₹)':round(b['equity'],2),'Return':percent((b['equity']/CAPITAL-1)*100),
                               'Open':len(b['positions']),'Closed':len(b['trades'])} for label,b in book['books'].items()]),hide_index=True)
    if len(next(iter(book['books'].values()))['curve'])>1:
        account_curve({label:{day:equity for day,equity,*_ in b['curve']} for label,b in book['books'].items()})
    model=st.radio('Paper account',list(book['books']),horizontal=True)
    a=book['books'][model]
    st.markdown(f"**Cash ₹{a['cash']:,.2f}**  ·  {len(a['pending'])} awaiting next open")
    if a['pending']:
        st.dataframe(pd.DataFrame([{'Share':r['symbol'],'Signal close':round(r['close'],2),'Stop distance':round(r['distance'],2)}
                                   for r in a['pending']]),hide_index=True)
    if a['positions']:
        st.markdown('#### Open positions')
        st.dataframe(pd.DataFrame([{'Share':r['symbol'],'Shares':r['qty'],'Entry':r['entry'],'Close':r['mark'],
                                   'Stop':round(r['stop'],2),'Target':round(r['target'],2),'Opened':r['day']}
                                   for r in a['positions'].values()]),hide_index=True)
    if a['trades']:
        st.markdown('#### Closed trades')
        trades=pd.DataFrame(a['trades'][::-1])
        st.dataframe(trades,hide_index=True)
        st.download_button('Save closed trades',trades.to_csv(index=False),'forward.csv','text/csv')
    with st.expander('Friday decisions'):
        if not book['weeks']:
            st.write('Awaiting the first Friday close.')
        for w in reversed(book['weeks']):
            st.write(f"{w['session']}  ·  Breadth {w['breadth']:.1%}  ·  "+(', '.join(w['plans'][model]) or 'No new positions'))
    st.caption('The accounts mark open positions at the latest close. The next successful scheduled scan can fill a saved plan using subsequent bars. Missed Friday decisions are never backfilled. A changed price basis or missing held quote can pause the books.')


def preview(status,venue,session,scheduled,today):
    if 'size' not in status:
        return
    friday=date.fromisoformat(session).weekday()==4
    cards(('Breadth',f"{status['breadth']:.1%}"),('Universe',str(status['size'])),('Eligible',str(status['eligible'])))
    if status['breadth']<=.4:
        st.warning('No new entries. At most 40% of the liquid universe closed above its 200-day average.')
    elif not friday or not scheduled or today.isoformat()!=session or status['problems']:
        st.info('Research preview only. New paper plans are recorded on eligible scheduled Friday scans.')
    else:
        st.info('Friday rankings. See Forward results for the plans that fit the available cash and slots.')
    model=st.radio('Ranking',list(RANKS),horizontal=True)
    picks=status['picks'][model]
    if picks:
        st.caption('Up to 20 ranked shares per venue. Scores measure relative standing and carry no probability of profit.')
        st.dataframe(pd.DataFrame([{'#':i,'Listing':r['ticker'],'Momentum':round(r['mom'],2),'AI rank score':round(r['score']*100,1),
                        '63d excess (pp)':round(r['rs']*100,2),'Close (₹)':round(r['close'],2),'Sector':r['sector']}
                        for i,r in enumerate(picks,1)]),hide_index=True)
        chosen=st.selectbox('Review a share',[r['ticker'] for r in picks])
        r=next(x for x in picks if x['ticker']==chosen)
        with st.container(border=True):
            st.markdown(f"**{r['name']}**  ·  {r['sector']}")
            st.write(f"Close ₹{r['close']:,.2f}  ·  Prior high ₹{r['high']:,.2f}  ·  Volume {r['volume']:.2f}×")
            st.write(f"Confirmed breakout {'yes' if r['broken'] else 'no'}  ·  Money flow {r['cmf']:+.2f}  ·  Contraction ratio {r['squeeze']:.2f}")
            st.dataframe(pd.DataFrame({'Factor':FEATURES,'Percentile':r['ranks']}),hide_index=True)
            st.caption('Hypothetical next-open levels for a 2R test. An actual gap or illiquid day can increase losses.')
            opening=st.number_input('Assumed next open (₹)',min_value=0.01,value=float(round(r['close'],2)),step=.05,
                                    key=f"open_{session}_{chosen}")
            if abs(opening/r['close']-1)>.0500000001:
                st.warning('This opening gap would skip the entry.')
            else:
                stop,target,risk=levels(opening,r['distance'])
                st.write(f"Stop ₹{stop:,.2f}  ·  Target ₹{target:,.2f}  ·  Risk per share ₹{risk:,.2f}")
            st.markdown('[Chart](https://www.tradingview.com/chart/?symbol='+quote(venue+':'+r['symbol'])+
                        ')  ·  [Company news](https://news.google.com/search?q='+quote(r['name']+' India stock')+')')
    elif status['breadth']>.4:
        st.info('No shares passed the entry checks.')
    with st.expander('Sector leadership and model update'):
        if status['sectors']:
            st.dataframe(pd.DataFrame(status['sectors']),hide_index=True)
        st.caption('Median 63-session performance relative to the liquid universe. Only groups with at least five known shares appear. Today’s industry labels are descriptive only.')
        st.write(f"{status['trained']} completed weekly samples  ·  Latest outcome {status['through'] or 'pending'}")
        if status['trained']>=20:
            st.dataframe(pd.DataFrame({'Factor':FEATURES,'Regression coefficient':[round(status['coefficients'][k],4) for k in FEATURES]}),hide_index=True)
        else:
            st.caption('The adaptive model uses the fixed score until 20 weekly samples have matured.')
    st.caption(f"{status['errors']} history errors  ·  {status['duplicates']} ambiguous identities excluded. Current listings and vendor adjustments differ from the historical archive.")
    rules()


def current(doc,mode,today):
    data=doc.get('leaders',{})
    if not data:
        st.info('This report predates version 2.0. Portfolio tests are ready now. The next successful After close directory scan adds current rankings.')
        return
    venue=st.radio('Exchange',['NSE','BSE'],horizontal=True)
    if data.get('error'):
        st.warning(data['error'])
    status=data.get('venues',{}).get(venue,{})
    for issue in status.get('problems',[]):
        st.warning(issue)
    if mode=='Forward results':
        forward(data.get('journal',{}),venue,doc['session'])
    else:
        preview(status,venue,doc['session'],doc['trigger']=='Scheduled',today)
