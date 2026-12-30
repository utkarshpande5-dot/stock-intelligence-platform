"""Run in GitHub Actions. No order, hosted AI, news or broker calls are used."""
from datetime import datetime,timedelta
import json
import os
import sys
import time

import pandas as pd
import app
from cryptography.fernet import InvalidToken
from services.leader_scan import LeadersBook
from services.market_scan import SAMPLE, directory, check, choose_list
from services.saved_scan import publish, FILE, unpack
from services.context import sectors, confirm_shortlists
from screeners.swing import StrategyBook
from services import fund_data,disclosures
from screeners.first_green import Study
from screeners.multifactor import FactorAudit
from services.session_repair import Repair
from screeners.regime import Breadth, FollowUp
from screeners import regime_report
from screeners.fund_swing import FundBook


def select(master, scope, selected):
    venues = ["NSE","BSE"]
    if scope == "starter":
        watch = choose_list(master,venues,"Starter check",[],False)
        if {w["ticker"] for w in watch} != set(SAMPLE):
            raise ValueError("Starter listing unavailable.")
        return "Starter check",watch
    if scope == "directory":
        return "Cash equity directory", choose_list(master,venues,"Cash equity directory",[],False)
    if scope != "watchlist":
        raise ValueError("Unknown scope.")
    requested = {token.strip().upper() for token in selected.split(",") if token.strip()}
    watch = choose_list(master,venues,"Select listings",requested,False)
    if not watch or requested != {x["ticker"] for x in watch}:
        raise ValueError("Watchlist missing from directory.")
    return "Personal watchlist",watch


def build(now, scheduled, scope, master, selected="", *,
          checker=check, deadline=None, pause=0.35, reader=None, sector_data=None, prior=None, fund_feed=None, forward=None, deal_feed=None, repair=None, regime_prior=None, leaders_prior=None):
    name,watch = select(master,scope,selected)
    if not watch:
        raise ValueError("No listings")
    cutoff = app.session_limit(now)
    if scheduled and cutoff != now.date():
        return None
    price,volume = 20.0,50000
    out,stop,failures=[], "", 0
    leaders=LeadersBook()
    book=StrategyBook(price,volume)
    studies=Study(deal_feed,disclosures.codes(master) if 'code' in master else {},str(cutoff-timedelta(days=365)))
    factors=FactorAudit(deal_feed)
    breadth=Breadth(studies.start,repair.dates) if repair else Breadth(studies.start)
    follow=FollowUp(regime_prior,scope,deal_feed)
    funds=FundBook(fund_feed) if fund_feed else None
    if funds:
        funds.ids.update(x['isin'] for r in (forward or []) for x in r['signals']
                         if x['state'] in ('Awaiting open','Awaiting full window','Missing open'))
    def observe(item,bars):
        try:
            breadth.add(item,bars)
            follow.observe(item,bars)
        except Exception:
            breadth.errors+=1
        leaders.observe(item,bars)
        book.record(item,bars)
        first = len(studies.records)
        studies.record(item,bars)
        factors.record(item, bars, studies.records[first:])
        if funds:
            funds.record(item,bars)
    extra={"recorder":observe} if checker is check else {}
    if reader is not None:
        extra["reader"]=reader
    for item in watch:
        if deadline is not None and time.monotonic()>=deadline:
            stop="Time budget reached. The remaining listings were not attempted."
            break
        def clean(raw,limit):
            bars=app.clean_bars(raw,limit)
            if repair:
                try:
                    return repair.apply(item,bars)
                except Exception:
                    repair.errors+=1
            return bars
        record=checker(item,now.date(),cutoff,price,volume,clean,app.indicators,**extra)
        out.append(record)
        failures=0 if record["session"] else failures+1
        if "RateLimit" in record["status"] or failures>=8:
            stop="The provider limited downloads or returned too many consecutive errors."
            break
        if pause and len(out)<len(watch):
            time.sleep(pause)
    if not out or not any(r["session"] for r in out):
        raise RuntimeError("No usable provider response.")
    session=max(r["session"] for r in out)
    if scheduled and session!=now.date().isoformat():
        return None
    screened=sum(r["status"]=="Checked" and r["session"]==session for r in out)
    if not screened and not any(r["status"] == "Below price or volume filter" and r["session"]==session for r in out):
        raise RuntimeError("No usable current history.")
    missing=sum(not r["session"] for r in out)
    if missing:
        stop=(stop + f" {missing} attempted listings returned no session.").strip()
    clean=json.loads(pd.DataFrame(out).to_json(orient="records", double_precision=10))
    blockers=[]
    if len(out)<len(watch):
        blockers.append("The scanner stopped before it attempted every requested listing.")
    if missing*10>len(out):
        blockers.append("Over 10% of attempted listings returned no session.")
    if (now.date()-datetime.fromisoformat(session).date()).days>4:
        blockers.append("The report is more than four calendar days old.")
    try:
        strategies=book.finish(session,blockers,sector_data,prior)
        json.dumps(strategies,allow_nan=False)
    except Exception as exc:
        strategies=dict(message="Strategy research unavailable. Check the other studies.",
                        error=type(exc).__name__)
        print("Strategy research did not finish. See the report for details.")
    research=dict(error="Fund disclosures unavailable for this scan. No signals inferred from older data.")
    if funds:
        try:
            result=funds.finish(session,blockers)
            delayed=funds.finish(session,blockers,delay=30)
            result['lag30']=delayed['metrics']
            result['lag30stress']=delayed['stress']
            result['lag30controls']=delayed['controls']
            json.dumps(result,allow_nan=False)
            research=result
        except Exception as exc:
            print("Fund comparison unavailable. The rest of the report remains accessible.")
            research=dict(error="Fund research could not complete. "+type(exc).__name__)
    from screeners.fund_swing import update_forward
    try:
        record=update_forward(forward,scope,session,now,research,funds)
        json.dumps(record,allow_nan=False)
    except Exception:
        record=forward or []
        research['forward_warning']=True
    try:
        comparisons=studies.finish(session,blockers)
        json.dumps(comparisons,allow_nan=False)
    except Exception as exc:
        comparisons=dict(error="Paper studies unavailable. "+type(exc).__name__)
    try:
        factor_report = factors.finish(session, comparisons)
        json.dumps(factor_report, allow_nan=False)
    except Exception:
        factor_report = dict(error="Factor comparison unavailable. Other reports are unaffected.")
    try:
        regime=regime_report.finish(breadth,factors,factor_report,repair,regime_prior,scope,session,
                                    scheduled,blockers,follow)
        json.dumps(regime,allow_nan=False)
    except Exception:
        regime=dict(error="Breadth check unavailable for this scan.", log=regime_prior or [])
    try:
        ranks=leaders.finish(session,scope,scheduled,blockers,sector_data,leaders_prior,
                             getattr(deal_feed,'days',()),getattr(repair,'dates',()))
        json.dumps(ranks,allow_nan=False)
    except Exception as exc:
        ranks=dict(error="Ranking unavailable. "+type(exc).__name__,journal=leaders_prior or {})
    return dict(format=1, leaders=ranks, regime=regime, multi=factor_report, comparisons=comparisons, strategies=strategies, fund=research,forward=record, session=session, started=now.strftime("%d %b %Y · %H:%M IST"),
                trigger="Scheduled" if scheduled else "Manual test", scope=name,
                scope_id=scope, price=price, volume=volume, rules=[],
                rows=clean, requested=len(watch), screenable=screened, reason=stop)


def run():
    password=os.environ.pop("SCAN_PASSWORD","")
    if len(password.strip())<20 or len(password)>256:
        print("Add a separate SCAN_PASSWORD Actions secret of 20 to 256 characters.")
        return 1
    event=os.environ.get("GITHUB_EVENT_NAME","workflow_dispatch")
    scheduled=event=="schedule"
    scope=os.environ.get("SCAN_SCOPE","").strip().lower() or "starter"
    choice=os.environ.get("MANUAL_SCOPE","").strip().lower()
    if not scheduled and choice and choice!="configured":
        scope=choice
    if scope not in ("starter","watchlist","directory"):
        print("Choose starter, watchlist or directory for SCAN_SCOPE.")
        return 1
    now=datetime.now(app.IST)
    # The scheduled run checks one reference price first on non-trading days.
    # A single stale reference cannot be proof of an exchange holiday.
    if scheduled and scope=="directory":
        from services.market_scan import daily
        fresh=False
        for ref in ("TCS.NS","ICICIBANK.NS","TCS.BO"):
            try:
                d=app.clean_bars(daily(ref,app.session_limit(now)),app.session_limit(now))
                if not d.empty and d.index[-1].date()==now.date():
                    fresh=True
                    break
            except Exception:
                pass
        if not fresh:
            print("No current reference session confirmed. Prior report retained.")
            return 0
    master=directory(now.date())
    os.environ.pop("SCAN_FACTS",None)
    leaders_prior={}
    prior=None
    forward=[]
    regime_prior=[]
    if FILE.is_file():
        previous=unpack(FILE.read_bytes(),password)
        regime_prior=previous.get('regime',{}).get('log',[])
        forward=previous.get('forward',[])
        leaders_prior=previous.get('leaders',{}).get('journal',{})
        if previous.get('scope_id')==scope:
            from screeners.competition import reference_rule
            prior=reference_rule(previous)
        del previous
    try:
        feed=fund_data.fetch()
    except Exception:
        feed=None
        print("Monthly holdings unavailable. Continuing the original price scan.")
    try:
        deals=disclosures.fetch(app.session_limit(now))
    except Exception:
        deals=None
        print("Deal archive unavailable. First green checks will be unverified.")
    repair=Repair(app.session_limit(now),deals)
    report=build(now,scheduled,scope,master,os.environ.pop("SCAN_TICKERS",""),
                 deadline=time.monotonic()+285*60,sector_data=sectors(),prior=prior,fund_feed=feed,forward=forward,deal_feed=deals,
                 repair=repair,regime_prior=regime_prior,leaders_prior=leaders_prior)
    if not report:
        print("No new session confirmed. Prior report retained.")
        return 0
    # Intraday review is a bounded annotation and cannot affect model selection.
    if report['strategies'].get('market') and len(report['rows'])==report['requested']:
        confirm_shortlists(report['strategies'],time.monotonic()+90)
    if prior and not report['strategies'].get('replay'):
        report['strategies']['replay']=prior
    if not publish(report,password):
        print("A newer or more complete report already exists. It has been retained.")
        return 0
    print("Encrypted report verified." + (" Partial coverage. Open the report for details." if report["reason"] else ""))
    return 0


if __name__=="__main__":
    try:
        sys.exit(run())
    except InvalidToken:
        print("Saved report could not be opened. Restore its original SCAN_PASSWORD before retrying.")
        sys.exit(1)
    except ValueError:
        print("Invalid configuration or unexpected directory. Check scope and ticker suffixes.")
        sys.exit(1)
    except Exception:
        print("Scan could not complete. Check data availability and the job setup. Earlier report retained.")
        sys.exit(1)
