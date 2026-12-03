#!/usr/bin/env python3
"""Assess monthly scheduling capacity from recorded account evidence; never publish."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo

R = Path(__file__).resolve().parents[1]
TZ = ZoneInfo('America/Detroit')
DOC = 'https://help.metricool.com/main-differences-between-free-and-paid-plans-bl0v9'
MAX_AGE = dt.timedelta(hours=24)  # Local freshness policy, not a provider rule.


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.capacity-')
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def instant(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None: raise ValueError('Timestamp needs timezone')
    return parsed


def month(value):
    return value.astimezone(TZ).strftime('%Y-%m')


def accepted_month(row):
    value = row.get('scheduled_at')
    if not isinstance(value, dict): return None
    try:
        when = dt.datetime.fromisoformat(value['dateTime'])
        if when.tzinfo is None: when = when.replace(tzinfo=ZoneInfo(value['timezone']))
        return month(when)
    except (ValueError, KeyError, TypeError): return None


def identity(row):
    return str(row['metricool_id']) + ':' + row['platform']


def inventory(root, period):
    """Reserve known accepted placements once; include uncertain submitted attempts."""
    rows = load(root/'var/distribution.json', [])
    pending, live, unknown, excluded = {}, {}, {}, 0
    for row in rows:
        if row.get('edition') != 'video' or not row.get('metricool_id'):
            continue  # Native destinations are outside this Metricool allowance.
        if row.get('state', '').startswith('DRAFT'):
            excluded += 1; continue
        row_month = accepted_month(row)
        if row_month != period:
            if row_month is None: unknown[identity(row)] = {'reason': 'Accepted date missing', 'row': row}
            continue
        key = identity(row)
        if row.get('state') == 'LIVE': live[key] = row
        else: pending[key] = row  # Errors remain reserved until explicitly reconciled.
    for path in (root/'social/metricool').glob('*-request.json'):
        request = load(path, {})
        if request.get('receipt', {}).get('metricool_id'): continue
        try:
            payload = request.get('payload', {})
            info = json.loads(payload.get('info', '{}'))
            if info.get('draft'): continue
            target = month(instant(payload['date']))
        except (KeyError, ValueError, TypeError): target = None
        if target is None or target == period:
            unknown[str(path)] = {'reason': 'Unresolved submission; no remote ID', 'request_ref': str(path), 'target_month': target}
    return pending, live, unknown, excluded


def validate_observation(raw, now, require_fresh=False):
    if str(raw.get('brand_id')) != '7769084' or str(raw.get('user_id')) != '6074262':
        raise ValueError('Evidence must identify the exact authorized Metricool account')
    observed = instant(raw['observed_at'])
    if observed > now: raise ValueError('Evidence is dated in the future')
    if require_fresh and now-observed > MAX_AGE: raise ValueError('Observe the current account counter before recording stale evidence')
    if not raw.get('method') or not raw.get('exact_statement') or not raw.get('url', '').startswith('https://app.metricool.com/'):
        raise ValueError('Actual account observation provenance is required')
    for key in ('used', 'monthly_allowance'):
        if type(raw.get(key)) is not int or raw[key] < 0: raise ValueError('Nonnegative observed integer required: '+key)
    return observed


def record(root, evidence, now=None):
    """Register actual supplied observation, retaining its bytes/hash and known LIVE baseline."""
    now = now or dt.datetime.now(dt.timezone.utc)
    evidence = evidence.resolve(); raw = evidence.read_bytes(); value = json.loads(raw)
    observed = validate_observation(value, now, require_fresh=True)
    period = month(observed)
    if period != month(now): raise ValueError('New evidence must cover the current account month')
    _, live, _, _ = inventory(root, period)
    baseline = []
    for key, row in live.items():
        stamp = row.get('last_public_observed_at') or row.get('last_observed_at')
        if stamp and instant(stamp) <= observed: baseline.append(key)
    entry = {'period': period, 'registered_at': now.isoformat(), 'observation': value,
             'evidence_ref': str(evidence), 'evidence_sha256': hashlib.sha256(raw).hexdigest(),
             'baseline_known_live_ids': sorted(baseline)}
    path = root/'social/metricool/capacity-observations'/period/(observed.strftime('%Y%m%dT%H%M%S')+'.json')
    if path.exists() and load(path, {}).get('evidence_sha256') != entry['evidence_sha256']:
        raise ValueError('Conflicting observation timestamp; preserve the original')
    if not path.exists(): atomic(path, entry)
    return entry


def assess(root=R, target=None, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    target = target or now
    period = month(target)
    pending, live, unknown, drafts = inventory(root, period)
    paths = sorted((root/'social/metricool/capacity-observations'/period).glob('*.json'))
    entry = load(paths[-1], {}) if paths else {}
    observation = entry.get('observation', {})
    problems = []
    if not entry: problems.append('Fresh account usage and allowance evidence is required for '+period)
    else:
        try:
            observed = validate_observation(observation, now)
            if month(observed) != period: raise ValueError('Observation month does not match the placement month')
            if now-observed > MAX_AGE: raise ValueError('Account observation is older than the local 24-hour freshness policy')
            if hashlib.sha256(Path(entry['evidence_ref']).read_bytes()).hexdigest() != entry['evidence_sha256']:
                raise ValueError('Account evidence hash changed')
        except (ValueError, KeyError, OSError) as error: problems.append(str(error))
    baseline = set(entry.get('baseline_known_live_ids', []))
    new_live = sorted(set(live)-baseline) if entry else []
    used = observation.get('used')
    allowance = observation.get('monthly_allowance')
    conservative_used = used + len(new_live) if type(used) is int else None
    remaining = max(0, allowance-conservative_used) if type(allowance) is int and conservative_used is not None else None
    available = max(0, remaining-len(pending)-len(unknown)) if remaining is not None and not problems else 0
    if remaining is not None and len(pending)+len(unknown) >= remaining:
        problems.append('Existing accepted and unresolved placements reserve the remaining observed allowance')
    start = dt.datetime.strptime(period+'-01', '%Y-%m-%d').date()
    reset = (start.replace(day=28)+dt.timedelta(days=4)).replace(day=1).isoformat()
    return {'schema': 'sapp0-metricool-capacity-v1', 'captured_at': now.isoformat(), 'period': period,
            'state': 'AVAILABLE' if available else 'HOLD', 'reason': '; '.join(problems) or 'Fresh observed allowance covers additional placements',
            'provider_observation': observation, 'provider_reported_used': used, 'provider_reported_allowance': allowance,
            'observed_remaining_arithmetic': max(0, allowance-used) if type(used) is int and type(allowance) is int else None,
            'known_live_after_observation': len(new_live), 'conservative_used': conservative_used,
            'remaining_before_reservations': remaining, 'accepted_pending_in_month': len(pending),
            'unresolved_attempt_reservations': len(unknown), 'admissible_new_placements': available,
            'pending_excess_over_remaining': max(0, len(pending)-remaining) if remaining is not None else None,
            'reservation_details': [{'id': k, 'seq': v.get('seq'), 'platform': v.get('platform'), 'scheduled_at': v.get('scheduled_at'), 'state': v.get('state')} for k,v in pending.items()],
            'unresolved_details': list(unknown.values()), 'excluded_drafts': drafts,
            'evidence_ref': entry.get('evidence_ref'), 'evidence_sha256': entry.get('evidence_sha256'),
            'provider_rule_source': DOC, 'provider_rule': 'Calendar-month counter includes actual publications, not schedules. Scheduling above the allowance does not guarantee publication. Drafts are excluded until published.',
            'next_calendar_reset_date': reset, 'reset_clock_timezone': 'Not specified by the inspected provider documentation',
            'next_review_condition': 'Reconcile existing receipts continuously. Reobserve the account counter if allowance changes and on or after '+reset+' before admitting that month. Preserve unresolved old jobs until provider state is reconciled; no automatic retry or rescheduling.',
            'local_policy': 'Reserve accepted and unresolved placements. Require account evidence no older than 24 hours. This conservative gate is separate from provider enforcement.',
            'existing_receipt_reconciliation_allowed': True, 'automatic_publication': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['status', 'record'])
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--target', help='Timezone-aware target publication time')
    parser.add_argument('--write-status', action='store_true')
    args = parser.parse_args()
    if args.action == 'record':
        if not args.evidence: parser.error('--evidence is required')
        record(R, args.evidence)
    result = assess(target=instant(args.target) if args.target else None)
    if args.write_status: atomic(R/'var/metricool-capacity.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__': main()
