"""Weekly cash-equity ranking. One venue at a time, with no network or order APIs."""
from collections import deque
import numpy as np
import pandas as pd

FEATURES = ('Momentum','Relative strength','Peer strength','Accumulation','Contraction','Breakout')
PRIOR = np.array([.30,.20,.15,.10,.10,.15])
DEPTH = 253
COST = .0025  # per side
MIN_NAMES = 50
LIMIT = 10
HOLD = 63
RULE = 'leaders-2.0'
FIELDS = ('Open','High','Low','Close','Volume')


def percent(a):
    """Percentile with mean ranks for ties."""
    a = np.asarray(a)
    order = np.sort(a)
    return (np.searchsorted(order, a) + np.searchsorted(order, a, side='right')) / (2*len(a))


def levels(entry, distance, fee=COST):
    stop = entry - distance
    risk = entry * (1+fee) - stop * (1-fee)
    target = (entry*(1+fee) + 2*risk)/(1-fee)
    return stop, target, risk


def frame_at(m, t):
    """Use exactly 253 complete, unbroken observations ending at t. No future mask."""
    if t < DEPTH-1:
        return None
    op, hi, lo, cl, vol = m['prices']
    sel = np.flatnonzero((cl[t]>=20) & m['ordinary'][t] & (vol[t]>0))
    if len(sel) < MIN_NAMES:
        return None
    ix = slice(t-252, t+1)
    c = cl[ix][:,sel].astype(float)
    v = vol[t-19:t+1][:,sel].astype(float)
    valid = (np.isfinite(c).all(0) & (v.mean(0)>=50000)
             & (~m['reset'][t-251:t+1][:,sel].any(0)))
    value = np.median(c[-20:]*v,axis=0)
    broad = valid & (value>=5e7)
    idx = np.flatnonzero(broad)
    if len(idx)<MIN_NAMES:
        return None
    idx = idx[np.argsort(-value[idx],kind='stable')[:500]]
    liquid = value[idx]
    sel = sel[idx]
    c = c[:,idx]
    h = hi[t-20:t+1][:,sel].astype(float)
    l = lo[t-20:t+1][:,sel].astype(float)
    v = vol[t-20:t+1][:,sel].astype(float)
    p = c[-1]
    above = p > c[-200:].mean(0)
    r = np.diff(np.log(c),axis=0)
    sigma = np.maximum(r.std(axis=0,ddof=1)*np.sqrt(252), .01)
    mom = (.5*(p/c[-127]+p/c[0])-1)/sigma
    q = p/c[-64]-1
    rs = q-np.median(q)
    # Infer peers from past co-movement. Current sector classifications are display-only.
    residual = r[-126:]-np.median(r[-126:],axis=1,keepdims=True)
    residual -= residual.mean(axis=0)
    residual /= np.maximum(np.linalg.norm(residual,axis=0),1.e-8)
    sim = residual.T @ residual
    np.fill_diagonal(sim,-np.inf)
    peers = np.argpartition(-sim,9,axis=1)[:,:10]
    peer = np.median(rs[peers],axis=1)
    ranges = h-l
    flow = np.divide(2*c[-20:]-h[-20:]-l[-20:],ranges[-20:],
                     out=np.zeros_like(v[-20:]),where=ranges[-20:]>0)
    cmf = (flow*v[-20:]).sum(0)/v[-20:].sum(0)
    # Keep the signal candle out of the contraction baseline.
    squeeze = -(.5*ranges[-6:-1].mean(0)/np.maximum(ranges[:-1].mean(0),.01)
                + .5*v[-6:-1].mean(0)/v[:-1].mean(0))
    prior = h[:-1].max(0)
    ratio = v[-1]/v[:-1].mean(0)
    broken = (p>prior)&(ratio>=1)
    breakout = p/prior-1 + .03*broken
    tr = np.maximum(h[-14:],c[-15:-1])-np.minimum(l[-14:],c[-15:-1])
    distance = np.clip(3*tr.mean(0),.06*p,.15*p)
    x = np.column_stack([percent(f) for f in (mom,rs,peer,cmf,squeeze,breakout)])
    qualifies = (~(ranges[-20:]<=0).any(0)) & above & (mom>0) & (rs>0) & (p>c[-50:].mean(0))
    return dict(t=t, col=sel, x=x, breadth=float(above.mean()), allowed=qualifies,
                distance=distance, mom=mom, rs=rs, peer=peer, cmf=cmf, volume=ratio,
                high=prior, broken=broken, squeeze=-squeeze, close=p, turnover=liquid)


def learning_sample(m, f, asof):
    """Learn relative 20-session performance only when the label has matured."""
    t, col = f['t'],f['col']
    if t+20 > asof:
        return None
    op,_,_,cl,_ = m['prices']
    start = op[t+1,col]
    end = cl[t+20,col]
    valid = np.isfinite(start) & np.isfinite(end) & ~m['reset'][t+1:t+21][:,col].any(0)
    if valid.sum()<MIN_NAMES:
        return None
    x = f['x'][valid]-.5
    y = percent(end[valid]/start[valid])-.5
    return (x.T @ x/len(x), x.T @ y/len(x),t+20)


def snapshots(m, include_last=False):
    """Walk forward through Friday closes. A midweek snapshot is a preview only."""
    queue, history = deque(),deque(maxlen=52)
    for t, d in enumerate(m['days']):
        friday = d.weekday()==4
        if not friday and not (include_last and t==len(m['days'])-1):
            continue
        while queue and queue[0]['t']+20<=t:
            sample = learning_sample(m,queue.popleft(),t)
            if sample is not None:
                history.append(sample)
        f = frame_at(m,t)
        if f is None:
            continue
        if friday:
            queue.append(f)
        f['trained'] = len(history)
        f['through'] = history[-1][2] if history else None
        f['base'] = f['x'] @ PRIOR
        score = percent(f['base'])
        weights = np.zeros(len(PRIOR))
        if len(history)>=20:
            xx,xy,_ = zip(*history)
            weights=np.linalg.solve(np.mean(xx,0)+.05*np.eye(len(PRIOR)),np.mean(xy,0))
            score = .75*score + .25*percent((f['x']-.5)@weights)
        f['weights'] = weights
        f['score'] = score
        yield f


def shortlist(f, key='score'):
    # Same ceiling for candidates in live previews and historical portfolios.
    if f['breadth']<=.40:
        return []
    order = np.argsort(-f[key],kind='stable')
    return [int(i) for i in order if f['allowed'][i]][:20]


def dense(days, names):
    shape=(len(days),len(names))
    return dict(days=pd.DatetimeIndex(days),names=names,
                prices=np.full((5,*shape),np.nan,dtype='float64'),
                ordinary=np.zeros(shape,dtype=bool),reset=np.zeros(shape,dtype=bool))
