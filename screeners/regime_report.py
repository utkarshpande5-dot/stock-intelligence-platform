"""Report adapter. An incomplete sample must stay visibly incomplete."""
from collections import Counter
from screeners.regime import describe, forward, division, EXCHANGES


def finish(breadth, factors, multi, repair, prior, scope, session, scheduled, blockers, follow=None):
    health = list(blockers)
    if not multi.get('calendar') or not factors.feed or session not in factors.feed.seq:
        health.append('Session calendar is missing or ends before the report date.')
    if breadth.errors or any(multi.get('exchanges',{}).get(v,{}).get('error') for v in EXCHANGES):
        health.append('One or more histories failed the comparison checks.')
    if repair and (repair.errors or any(row.get('unavailable') for row in repair.summary())):
        health.append('At least one special-session file or price repair was unavailable.')
    usable = not health and not multi.get('error') and scope=='directory'
    log = forward(prior,scope,session,scheduled,breadth,factors,usable,follow)
    if scope!='directory':
        health.append('A full directory scan is needed to measure market breadth.')
    results = {}
    for ex in EXCHANGES:
        if multi.get('error') or multi['exchanges'][ex].get('error'):
            results[ex] = dict(error='Paired outcomes could not be reconciled.')
            continue
        detail = describe(factors.data[ex],breadth,ex,session)
        active = [r for r in log if r['scope']==scope and r['venue']==ex]
        detail['forward'] = dict(count=len(active), states=dict(Counter(r['status'] for r in active)),
                                 result=division([r for r in active if 'long' in r]))
        results[ex] = detail
    return dict(exchanges=results, log=log, issues=health,
                sources=repair.summary() if repair else [], session=session)
