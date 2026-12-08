"""Biweekly payout calendar. East Africa Time, full 14-day hold. No money transfer."""
from datetime import datetime, timedelta, timezone
import os
EAT=timezone(timedelta(hours=3),'EAT')
ANCHOR=datetime(2026,12,18,tzinfo=EAT)
INTERVAL=timedelta(days=14)

def enabled():
    return os.getenv('AWH_AUTO_MARK_PAID','0').strip().lower() in ('1','true','yes')

def parse(value):
    try:
        d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return d.astimezone(EAT) if d.tzinfo else None
    except (ValueError,TypeError): return None

def current_cycle(now):
    now=now.astimezone(EAT)
    if now<ANCHOR:return None
    return ANCHOR+((now-ANCHOR)//INTERVAL)*INTERVAL

def next_cycle(now):
    previous=current_cycle(now)
    return previous+INTERVAL if previous else ANCHOR

def eligible_cycle(task, recorded_at=None):
    if task['status']!='Finished': return None
    paid,release,finished=(parse(task[k]) for k in ('client_paid_at','hold_release_at','last_finished_at'))
    if not all((paid,release,finished)):return None
    eligible=max(paid+INTERVAL,release,finished)
    if recorded_at is not None:
        recorded=parse(recorded_at)
        if recorded is None:return None
        eligible=max(eligible,recorded)
    if eligible<=ANCHOR:return ANCHOR
    q,r=divmod(eligible-ANCHOR,INTERVAL)
    return ANCHOR+(q+bool(r))*INTERVAL

def cycle_info(now):
    return {'automatic':enabled(),'timezone':'Africa/Nairobi','first_friday':ANCHOR.date().isoformat(),'next_friday':next_cycle(now).date().isoformat(),'last_friday':current_cycle(now).date().isoformat() if current_cycle(now) else None,'cutoff':'00:00 EAT','hold_days':14,'interval_days':14}
