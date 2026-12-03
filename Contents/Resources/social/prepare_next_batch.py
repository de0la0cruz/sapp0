#!/usr/bin/env python3
"""Prepare local posting references. No upload, schedule or browser actions."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

RESOURCES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RESOURCES))
import catalog

PREPARATION_ID = 'original-series-social-20261203'
WORKSPACE = Path('/Users/edgardelacruz/Documents/Codex/2026-10-29/dow')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + '\n'
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def checked_ref(ref, alternate=None):
    original = Path(ref['path'])
    path = alternate or (original if original.is_absolute() else WORKSPACE / original)
    actual = digest(path)
    if actual != ref['sha256'] or path.stat().st_size != ref['bytes']:
        raise ValueError('Changed source: ' + str(path))
    return {'path': str(path), 'sha256': actual, 'bytes': path.stat().st_size}


def verify_episode(episode, video_index):
    seq = episode['seq']
    packets = [p for base in (catalog.ARCHIVE, catalog.SOURCE)
               for p in (base / 'POSTING').glob(f'{seq:03d}_CAPTION_PACKET.v*.json')]
    packet_path = max(packets, key=catalog.version)
    sidecar_hash = packet_path.with_suffix(packet_path.suffix + '.sha256').read_text().split()[0]
    if digest(packet_path) != sidecar_hash:
        raise ValueError('Caption packet checksum mismatch: ' + str(packet_path))
    packet = json.loads(packet_path.read_text())
    row = video_index[seq]
    video = checked_ref(packet['video_ref'], catalog.media('VIDEOS', episode['file']))
    if video['sha256'] != row['sha256'] or video['bytes'] != int(row['bytes']):
        raise ValueError(f'Episode {seq}: video index differs from caption packet')
    essay = checked_ref(packet['essay_ref'], catalog.media('ESSAYS', Path(packet['essay_ref']['path']).name))
    gate = checked_ref(packet['delivery_gate_ref'])
    review = json.loads(Path(gate['path']).read_text())
    if review.get('result') != 'CHECKED_NO_FINDINGS' or not review.get('delivery_manifest_verified'):
        raise ValueError(f'Episode {seq}: delivery review has unresolved findings')
    probe = subprocess.run(['/opt/homebrew/bin/ffprobe', '-v', 'error', '-show_entries',
                            'format=duration:stream=codec_type,codec_name,width,height',
                            '-of', 'json', video['path']], capture_output=True, text=True,
                           check=True, timeout=30)
    media = json.loads(probe.stdout)
    if abs(float(media['format']['duration']) - float(row['seconds'])) > 0.2:
        raise ValueError(f'Episode {seq}: duration differs from index')
    captions = RESOURCES / 'social' / 'captions' / f'{seq:03d}.txt'
    atomic(captions, packet['caption'].rstrip() + '\n')
    return {'seq': seq, 'name': episode['name'], 'video': video, 'essay': essay,
            'caption_packet': {'path': str(packet_path), 'sha256': sidecar_hash},
            'caption_file': str(captions), 'caption_sha256': digest(captions),
            'caption_characters': len(packet['caption']), 'delivery_gate': gate,
            'media_probe': media, 'youtube_title': packet.get('youtube_title'),
            'made_for_kids': packet.get('made_for_kids'),
            'audience_basis': packet.get('audience_basis'),
            'historical_packet_pause': packet.get('posting_paused'),
            'current_authorization': 'Owner explicitly requested continuing all original-series platforms on 2026-12-03.',
            'scope': 'Hashes and media metadata checked; prior delivery review reused. No new human listening or remote playback audit.'}


def append_pending(path, rows):
    # Preserve every existing receipt and pending row, including other operators' editions.
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = json.loads(path.read_text()) if path.exists() else []
        if not isinstance(old, list):
            raise ValueError('distribution.json must be a list')
        known = {(r['seq'], r['edition'], r['platform']) for r in old}
        additions = [r for r in rows if (r['seq'], r['edition'], r['platform']) not in known]
        if additions or not path.exists():
            atomic(path, old + additions)
        return len(additions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--per-platform', type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.per_platform <= 20:
        parser.error('--per-platform must be between 1 and 20')
    snapshot = catalog.snapshot()
    # The published-source catalog determines eligibility; local preparation is not publication.
    base_posts = catalog.posts_by_episode()
    video_index = catalog.table('VIDEOS')
    existing = json.loads((RESOURCES/'var/distribution.json').read_text()) if (RESOURCES/'var/distribution.json').exists() else []
    by_key = {(r['seq'], r['edition'], r['platform']): r for r in existing}
    selected = {}
    placements = []
    deferred = []
    states = {
        'Facebook': ('PENDING · ACCOUNT MISMATCH', 'Metricool Facebook is edgar.dela.cruz (1283123351561262); configured destination is AntiGod NotGod.'),
        'Instagram · Edgar': ('PENDING · MEDIA DELIVERY', 'Account matches. Local MP4 upload requires a working first-party UI or supported configured Metricool API authorization.'),
        'Instagram · Pure': ('PENDING · ACCOUNT ROUTE', 'pure_atheologist is not connected to this Metricool brand; native Chrome is unavailable.'),
        'X': ('PENDING · BROWSER ROUTE', 'Use the established @pornotheologist browser route; X is not connected to this Metricool brand.'),
        'Bluesky': ('PENDING · FORMAT REVIEW', 'Full caption exceeds 300 characters and full original exceeds documented Metricool Bluesky media limits. No trimming or text substitution performed.'),
        'YouTube': ('PENDING · MEDIA DELIVERY', 'Exact channel UCu8m4hZOpTtpmazTa3WffRg matches. Supported first-party media upload remains unavailable.')}
    for platform in catalog.SOCIAL:
        count = 0
        for episode in snapshot['episodes']:
            if not episode['video']:
                continue
            seq = episode['seq']
            observed = base_posts.get((seq, platform), {}).get('state', 'READY')
            if observed in ('GEN', 'CAPTION-DRAFT / HELD', 'CAPTION-PENDING', 'CAPTION-REVIEWED / GLOBAL-HOLD'):
                observed = 'READY'  # Current owner continuation supersedes the historical global hold.
            overlay = by_key.get((seq, 'video', platform))
            if overlay and overlay.get('preparation_id') != PREPARATION_ID:
                deferred.append({'seq': seq, 'platform': platform, 'state': overlay['state'], 'reason': 'Existing operational record preserved; reconcile before retry.'})
                continue
            if observed != 'READY':
                if observed != 'LIVE':
                    deferred.append({'seq': seq, 'platform': platform, 'state': observed, 'reason': 'Prior state requires reconciliation; not automatically retried.'})
                continue
            if seq not in selected:
                selected[seq] = verify_episode(episode, video_index)
            state, reason = states[platform]
            placements.append({'seq': seq, 'edition': 'video', 'platform': platform,
                               'state': state, 'url': None, 'preparation_id': PREPARATION_ID,
                               'reason': reason, 'video_sha256': selected[seq]['video']['sha256']})
            count += 1
            if count >= args.per_platform:
                break
    now = datetime.now(timezone.utc).isoformat()
    plan = {'schema': 'sapp0-local-social-preparation-v1', 'preparation_id': PREPARATION_ID,
            'captured_at': now, 'state': 'PREPARED_LOCALLY_NOT_SCHEDULED',
            'existing_catalog_counts': snapshot['counts'], 'prepared_episodes': list(selected.values()),
            'placements': placements, 'deferred_existing_records': deferred,
            'new_remote_submissions': 0, 'new_remote_schedules': 0, 'new_verified_publications': 0,
            'source_manifest': str(catalog.latest_data('POSTING', 'PUBLICATION_MANIFEST.v*.json')),
            'source_video_index': str(catalog.latest_data('VIDEOS', 'INDEX.v*.tsv')),
            'originals_modified': False, 'duplicate_policy': 'Do not retry SUBMITTED, uncertain draft, or existing receipt without reconciliation.'}
    atomic(RESOURCES/'social/next-batch.json', plan)
    added = append_pending(RESOURCES/'var/distribution.json', placements)
    print(json.dumps({'prepared_unique_videos': len(selected), 'placements': len(placements),
                      'pending_rows_added': added, 'new_publications': 0, 'next_batch': str(RESOURCES/'social/next-batch.json')}))


if __name__ == '__main__':
    main()
