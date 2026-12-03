#!/usr/bin/env python3
"""Audit accepted original-video slots without changing any request or remote post."""
import datetime as dt
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo
from metricool_ops import D, R, atomic

POLICY = {'instagram': (32, 50), 'youtube': (150, 10)}


def audit(records):
    findings, holds, seen_pairs, seen_ids = [], [], set(), {}
    slots = {network: [] for network in POLICY}
    for filename, request in records:
        network = request.get('network') or Path(filename).stem.split('-')[1]
        if network not in POLICY:
            continue
        seq = request.get('seq')
        pair = (seq, network)
        if pair in seen_pairs:
            findings.append({'file': filename, 'issue': 'Duplicate episode/network request'})
        seen_pairs.add(pair)
        receipt = request.get('receipt', {})
        remote_id = receipt.get('metricool_id')
        if not remote_id:
            holds.append({'seq': seq, 'network': network, 'state': request.get('state')})
            continue
        remote_id = str(remote_id)
        if remote_id in seen_ids:
            findings.append({'file': filename, 'issue': 'Shared remote ID', 'other': seen_ids[remote_id]})
        seen_ids[remote_id] = filename
        accepted = receipt.get('scheduled_at')
        try:
            if not isinstance(accepted, dict):
                raise ValueError('Missing actual accepted publicationDate')
            when = dt.datetime.fromisoformat(accepted['dateTime'])
            if when.tzinfo is None:
                when = when.replace(tzinfo=ZoneInfo(accepted['timezone']))
            slots[network].append(when.astimezone(dt.timezone.utc))
        except (KeyError, ValueError, TypeError) as error:
            findings.append({'file': filename, 'issue': str(error)})
    networks = {}
    for network, (spacing, limit) in POLICY.items():
        times = sorted(slots[network])
        gaps = [(b-a).total_seconds()/60 for a,b in zip(times, times[1:])]
        count = max((sum(t <= x < t+dt.timedelta(hours=24) for x in times) for t in times), default=0)
        if gaps and min(gaps) < spacing:
            findings.append({'network': network, 'issue': 'Accepted spacing below policy', 'minimum_gap_minutes': min(gaps)})
        if count > limit:
            findings.append({'network': network, 'issue': 'Accepted rolling24h count exceeds policy', 'count': count})
        networks[network] = {'accepted_receipts': len(times), 'max_accepted_slots_in_half_open_24h': count,
                             'conservative_daily_limit': limit, 'minimum_gap_minutes': min(gaps) if gaps else None,
                             'last_slot': times[-1].astimezone(ZoneInfo('America/Detroit')).isoformat() if times else None}
    return {'captured_at': dt.datetime.now(dt.timezone.utc).isoformat(),
            'result': 'FINDINGS' if findings else 'CHECKED_NO_FINDINGS', 'networks': networks,
            'findings': findings, 'unresolved_attempts': holds,
            'source': 'Actual accepted Metricool publicationDate values in durable receipts. No requested-date fallback.',
            'scope': 'Episode/network duplicates, shared remote IDs, accepted spacing and half-open rolling24h counts. Historical other-route publications excluded. No social or request mutation.'}


def main():
    records, digest = [], hashlib.sha256()
    for path in sorted(D.glob('*-request.json')):
        raw = path.read_bytes()
        records.append((path.name, json.loads(raw)))
        digest.update(path.name.encode()+b'\0'+hashlib.sha256(raw).digest())
    result = audit(records)
    result['request_snapshot_sha256'] = digest.hexdigest()
    atomic(R/'var/social-schedule-audit.json', result)
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result['findings'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
