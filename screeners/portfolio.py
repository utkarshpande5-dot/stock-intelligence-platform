"""Long cash positions with shared capital and trading costs. No broker access."""
from collections import Counter
import math
import numpy as np
import pandas as pd
from screeners.leaders import COST, HOLD, LIMIT, levels, shortlist

CAPITAL = 1_000_000.
MODELS = {'Adaptive 2R':('score',False),'Fixed 2R':('base',False),
          'Momentum 2R':('mom',False),'Liquidity 2R':('turnover',False),
          'Adaptive trail':('score',True),'Momentum trail':('mom',True),
          'Liquidity trail':('turnover',True)}


def simulate(m, frames, start, end, key='score', trail=False, fee=COST, capital=CAPITAL, flat=frozenset(), account=None):
    days = m['days']
    dates = days.strftime('%Y-%m-%d').tolist()
    first = days.searchsorted(pd.Timestamp(start))
    last = days.searchsorted(pd.Timestamp(end),side='right')-1
    forward = account is not None
    if forward:
        # Resume from yesterday's encrypted state. Only the current close can make a new plan.
        if account:
            if account['date'] >= dates[last]:
                raise ValueError('Already saved')
            first = dates.index(account['date'])+1
        else:
            first=last
    if first>last or (first==last and not forward):
        raise ValueError('Too few sessions')
    op,hi,lo,cl,vol = m['prices']
    plans = {s['t']:s for s in frames if days[s['t']].weekday()==4}
    cash = equity = float(capital)
    receivable=0.
    positions, pending, trades, curve = {}, [], [], []
    counts = Counter()
    if account:
        index={name:i for i,name in enumerate(m['names'])}
        cash,equity=account['cash'],account['equity']
        for code,prev in account['positions'].items():
            j=index[code]
            mark=cl[first-1,j]
            if not np.isfinite(mark) or abs(mark-prev['mark'])>max(.011,prev['mark']*.0001):
                raise ValueError('History revised')
            positions[j]=dict(prev,day=dates.index(prev['day']),signal=dates.index(prev['signal']))
        for order in account['pending']:
            j=index[order['code']]
            if not np.isclose(cl[first-1,j],order['close'],atol=.011,rtol=.0001):
                raise ValueError('Signal close revised')
            pending.append((j,order['close'],order['distance'],order['symbol']))
        counts.update(account['counts'])
    def sell(j,price,reason):
        nonlocal cash
        p=positions.pop(j)
        amount=price*p['qty']*(1-fee)
        pnl=amount-p['basis']+p['income']
        cash+=amount
        trades.append(dict(symbol=p['symbol'],signal=dates[p['signal']],entry_day=dates[p['day']],
                           exit_day=dates[t],entry=round(p['entry'],3),exit=round(price,3),
                           initial_stop=round(p['initial_stop'],5),
                           initial_target=None if trail else round(p['initial_target'],5),
                           planned_risk=round(p['risk'],5), signal_close=round(p['signal_close'],5),
                           qty=p['initial'],income=p['income'],adjustment=p['qty']/p['initial'],reason=reason,
                           net_r=round(pnl/p['risk'],5),pnl=round(pnl,4),cost=round(fee*(p['entry']*p['initial']+price*p['qty']),4)))
    for t in range(first,last+1):
        # Set aside only yesterday's free cash. Sales cannot pay for same-open buys.
        for j,close,distance,symbol in pending:
            price=op[t,j]
            if (m['reset'][t,j] or not np.isfinite(price) or price<=distance
                    or abs(price/close-1)>.0500000001):
                counts['Skipped open']+=1
                continue
            # Keep the base plan unchanged when stressing fees.
            stop,target,risk=levels(price,distance)
            qty=int(min(equity*.01/risk, equity/LIMIT/(price*(1+fee)), cash/(price*(1+fee))))
            if qty<1:
                counts['No cash']+=1
                continue
            basis=qty*price*(1+fee)
            cash-=basis
            positions[j]=dict(day=t,signal=t-1,entry=price,symbol=symbol,initial=qty,qty=qty,basis=basis,
                              initial_stop=stop,initial_target=target,signal_close=close,
                              income=0.,risk=qty*risk,stop=stop,target=target,mark=price,miss=0,delayed=False)
        pending=[]
        for j,p in list(positions.items()):
            if forward and (m['reset'][t,j] or not np.isfinite(cl[t,j])):
                raise ValueError('Position needs a price or event review')
            income=m.get('specials',{}).get((t,j),0.)*p['qty']
            if income:
                p['income']+=income
                receivable+=income
                counts['Special dividends']+=1
            factor=m['changes'].get((t,j),1.)
            if factor!=1:
                counts['Adjusted']+=1
                p['qty']*=factor
                for field in ('stop','target','mark'):
                    p[field]/=factor
            elif m['reset'][t,j]:
                counts['Other event']+=1
            if not np.isfinite(cl[t,j]):
                p['miss']+=1
                counts['Missing marks']+=1
                if p['miss']>=20 or (t==last and not forward):
                    sell(j,0.,'Unpriced')
                continue
            p['miss']=0
            p['mark']=cl[t,j]
            age=t-p['day']+1
            due=age>=(126 if trail else HOLD)
            if hi[t,j]<=lo[t,j]:
                counts['Locked bars']+=1
                p['delayed'] |= bool(due or cl[t,j]<=p['stop'])
                if t==last and not forward:
                    sell(j,0.,'Unpriced')
                continue
            opening=op[t,j]
            if p['delayed']:
                sell(j,opening,'Delayed exit')
            elif opening<=p['stop']:
                sell(j,opening,'Gap stop')
            elif not trail and opening>=p['target']:
                sell(j,p['target'],'Target')
            elif lo[t,j]<=p['stop']:
                sell(j,p['stop'],'Stop')
            elif not trail and hi[t,j]>=p['target']:
                sell(j,p['target'],'Target')
            elif (t,j) in flat:
                sell(j,p['mark'],'Event close')
            elif due or (t==last and not forward):
                sell(j,p['mark'],'Time' if due else 'End of test')
            elif trail:
                # Today's close can change only tomorrow's stop. No profit ceiling.
                p['stop']=max(p['stop'],p['mark']*.85)
        value=sum(p['qty']*p['mark'] for p in positions.values())
        equity=cash+value+receivable
        assert cash>=-1e-6 and len(positions)<=LIMIT
        curve.append((dates[t],equity,len(positions),value/equity if equity else 0.))
        if t in plans and (t==last if forward else t<last) and len(positions)<LIMIT:
            f=plans[t]
            for i in shortlist(f,key):
                j=int(f['col'][i])
                if j not in positions:
                    symbol=m['symbols'][m['sym'][t,j]] if not forward else m['symbols'][j]
                    pending.append((j,float(f['close'][i]),float(f['distance'][i]),symbol))
                if len(positions)+len(pending)>=LIMIT:break
    if forward:
        ledger=account.get('trades',[])+trades
        if abs(capital+sum(x['pnl'] for x in ledger)-cash-sum(p['basis'] for p in positions.values()))>.001*max(len(ledger),1):
            raise ValueError('Forward cash ledger mismatch')
        orders=[dict(code=m['names'][j],symbol=s,close=c,distance=d) for j,c,d,s in pending]
        holdings={m['names'][j]:dict(p,day=dates[p['day']],signal=dates[p['signal']]) for j,p in positions.items()}
        return dict(date=dates[last], cash=cash, equity=equity, counts=dict(counts),
                    positions=holdings, pending=orders, trades=ledger,
                    curve=account.get('curve',[])+[list(v) for v in curve])
    if abs(capital+sum(x['pnl'] for x in trades)-cash-receivable)>.001*max(len(trades),1):
        raise ValueError('Cash ledger mismatch')
    return curve,trades,dict(counts)


def metrics(curve,trades,counts,capital=CAPITAL):
    if not trades:
        return dict(trades=0)
    days,equity,names,invested=zip(*curve)
    x=np.r_[capital,equity]
    years=(pd.Timestamp(days[-1])-pd.Timestamp(days[0])).days/365.25
    pnl=np.array([r['pnl'] for r in trades])
    risk=np.array([r['net_r'] for r in trades])
    def pct(v):
        return round(float(100*v),3)
    top=math.ceil(len(trades)*.01)
    annual={}
    prev=capital
    monthly={}
    for d,v in zip(days,equity):
        annual[d[:4]]=v
        monthly[d[:7]]=round(float(v),2)
    for yr,v in annual.items():
        annual[yr],prev=pct(v/prev-1),v
    return dict(trades=len(trades),first=days[0],last=days[-1],capital=capital,final=round(float(x[-1]),2),
                total=pct(x[-1]/capital-1),cagr=pct((x[-1]/capital)**(1/years)-1),
                drawdown=pct(np.min(x/np.maximum.accumulate(x)-1)),win=pct(np.mean(pnl>0)),
                exposure=pct(np.mean(invested)),mean_r=round(float(risk.mean()),4),
                worst=round(float(risk.min()),3),without_top=round(float(np.sort(risk)[:-top].mean()),4) if len(risk)>=100 else None,
                profit_factor=round(float(pnl[pnl>0].sum()/-pnl[pnl<0].sum()),3) if np.any(pnl<0) else None,
                costs=round(float(sum(r['cost'] for r in trades)),2),counts=counts,
                reasons=dict(Counter(x['reason'] for x in trades)),annual=annual,monthly=monthly)


def compare(m,frames,start,end,export=None):
    result={}
    for name,(key,trail) in MODELS.items():
        path,ledger,issues=simulate(m,frames,start,end,key,trail)
        row=metrics(path,ledger,issues)
        stress=metrics(*simulate(m,frames,start,end,key,trail,fee=2*COST))
        row['stress']=stress.get('cagr')
        if export:
            export(name,path,ledger)
        result[name]=row
    return result
