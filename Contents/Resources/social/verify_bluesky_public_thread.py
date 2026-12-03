#!/usr/bin/env python3
"""Verify the actual public attached-video thread when planner child states lag."""
import argparse
import datetime
import hashlib
import json
import re
from urllib.parse import urlencode, urlparse, urljoin
from urllib.request import urlopen
from metricool_ops import R, atomic, upsert


def validate(manifest, thread, account, root_key):
    root = thread['post']
    author = root['author']
    root_uri = root['uri']
    expected_root = f'at://{author["did"]}/app.bsky.feed.post/{root_key}'
    if author['handle'] != account or root_uri != expected_root:
        raise ValueError('Public root/account does not match the authorized receipt')
    result = []
    node = thread
    parent = None
    for part in manifest['parts']:
        post = node['post']
        record = post['record']
        if post['author']['did'] != author['did'] or post['author']['handle'] != account:
            raise ValueError('Thread reply belongs to another account')
        if record['text'] != part['text']:
            raise ValueError('Public caption does not match the complete frozen part')
        if parent and (record.get('reply', {}).get('parent', {}).get('uri') != parent or
                       record.get('reply', {}).get('root', {}).get('uri') != root_uri):
            raise ValueError('Public reply chain differs from reviewed thread')
        embed = post.get('embed', {})
        if embed.get('$type') != 'app.bsky.embed.video#view' or not embed.get('playlist') or not embed.get('cid'):
            raise ValueError('Public post does not contain an available attached video')
        key = post['uri'].rsplit('/', 1)[-1]
        if not re.fullmatch(r'[a-z0-9]+', key):
            raise ValueError('Unexpected public post key')
        result.append({'part': part['part'], 'uri': post['uri'],
                       'url': f'https://bsky.app/profile/{account}/post/{key}',
                       'source_sha256': part['sha256'], 'video_cid': embed['cid'],
                       'video_playlist': embed['playlist'], 'caption_exact': True,
                       'parent_uri': parent, 'verified_published': True})
        parent = post['uri']
        if len(result) < len(manifest['parts']):
            next_text = manifest['parts'][len(result)]['text']
            matches = [x for x in node.get('replies', []) if x.get('post', {}).get('record', {}).get('text') == next_text and x.get('post', {}).get('author', {}).get('did') == author['did']]
            if len(matches) != 1:
                raise ValueError('Missing or ambiguous next published video part')
            node = matches[0]
    return result


def playlist_duration(url):
    def read(target):
        parsed = urlparse(target)
        if parsed.scheme != 'https' or parsed.netloc != 'video.bsky.app':
            raise ValueError('Unexpected public playback origin')
        with urlopen(target, timeout=30) as response:
            return response.read(1024 * 1024).decode('utf-8')
    playlist = read(url)
    if '#EXT-X-STREAM-INF:' in playlist:
        variant = next(x.strip() for x in playlist.splitlines() if x.strip() and not x.startswith('#'))
        playlist = read(urljoin(url, variant))
    durations = [float(x) for x in re.findall(r'^#EXTINF:([0-9.]+),', playlist, re.MULTILINE)]
    if not durations or '#EXT-X-ENDLIST' not in playlist:
        raise ValueError('Playback manifest is empty or not complete')
    return sum(durations)


def main(seq):
    d = R / 'social/bluesky-threads' / f'{seq:03d}'
    receipt = json.loads((d / 'thread-receipt.json').read_text())
    manifest = json.loads((d / 'manifest.json').read_text())
    account = receipt['account']
    parsed = urlparse(receipt.get('url') or '')
    match = re.fullmatch(r'/profile/' + re.escape(account) + r'/post/([a-z0-9]+)', parsed.path)
    if parsed.scheme != 'https' or parsed.netloc != 'bsky.app' or not match:
        raise ValueError('Requires the already observed root destination permalink')
    uri = f'at://{account}/app.bsky.feed.post/{match[1]}'
    endpoint = 'https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread?' + urlencode({'uri': uri, 'depth': 100, 'parentHeight': 0})
    with urlopen(endpoint, timeout=30) as response:
        observed = json.load(response)
    parts = validate(manifest, observed['thread'], account, match[1])
    for public, original in zip(parts, manifest['parts']):
        duration = playlist_duration(public['video_playlist'])
        if abs(duration - original['duration_seconds']) > 1.0:
            raise ValueError('Public playback duration differs from the complete source part')
        public['playback_duration_seconds'] = duration
        public['source_duration_seconds'] = original['duration_seconds']
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    observation = d / 'public-thread-verified-observation.json'
    atomic(observation, observed)
    proof = {'state': 'PUBLIC_COMPLETE_VIDEO_THREAD_VERIFIED', 'seq': seq,
             'metricool_uuid': receipt['metricool_uuid'], 'account': account,
             'observed_at': timestamp, 'endpoint': endpoint,
             'observation_ref': str(observation), 'observation_sha256': hashlib.sha256(observation.read_bytes()).hexdigest(),
             'parts': parts, 'scope': 'Actual public actor, all frozen captions, attached-video embeds, complete HLS playback durations and consecutive reply references verified. No new submission or human listening claim.'}
    proof_path = d / 'public-thread-verification.json'
    atomic(proof_path, proof)
    for old, new in zip(receipt['parts'], parts):
        old['provider_verified_published'] = old['verified_published']
        old.update(url=new['url'], verified_published=True, public_video_cid=new['video_cid'])
    receipt.update(state='LIVE', published_parts=len(parts),
                   public_verification_ref=str(proof_path), public_verification_sha256=hashlib.sha256(proof_path.read_bytes()).hexdigest(),
                   last_public_observed_at=timestamp,
                   verification='Every consecutive part independently verified in the actual public Bluesky thread with exact caption, authorized actor and attached-video embed. Planner child statuses may lag.')
    atomic(d / 'thread-receipt.json', receipt)
    upsert(receipt)
    print(json.dumps({'seq': seq, 'state': 'LIVE', 'verified_parts': len(parts), 'url': receipt['url'], 'proof': str(proof_path)}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seq', type=int, required=True)
    main(p.parse_args().seq)
