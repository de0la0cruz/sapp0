#!/usr/bin/env python3
"""Verify full public Pages media bytes before allowing a MIME-repair submission."""
import argparse
import hashlib
import json
from urllib.request import Request, urlopen
from release_originals import RES, atomic, now


def verify(seq, part):
    path = RES / 'social/bluesky-threads' / f'{seq:03d}' / f'pages-part-{part:02d}.json'
    record = json.loads(path.read_text())
    expected = f'https://de0la0cruz.github.io/apple-feeds/original-thread-media/{seq:03d}-part-{part:02d}-{record["sha256"]}.mp4'
    if record['url'] != expected:
        raise ValueError('Unexpected immutable public origin')
    h = hashlib.sha256()
    size = 0
    with urlopen(Request(expected, headers={'User-Agent': 'Sapp0-Media-Verification/1'}), timeout=120) as response:
        mime = response.headers.get('Content-Type', '').split(';')[0].strip().lower()
        if response.status != 200 or response.geturl() != expected or mime != 'video/mp4':
            raise ValueError(f'Unexpected final HTTP response: {response.status}, {mime}, {response.geturl()}')
        for chunk in iter(lambda: response.read(1024 * 1024), b''):
            size += len(chunk)
            if size > record['bytes']:
                raise ValueError('Remote content exceeds expected size')
            h.update(chunk)
    if size != record['bytes'] or h.hexdigest() != record['sha256']:
        raise ValueError('Full remote media digest/size differs from reviewed part')
    record.update(state='PAGES_HTTP_MIME_HASH_VERIFIED', http_status=200,
                  http_content_type=mime, http_bytes=size, http_sha256=h.hexdigest(),
                  http_verified_at=now(), verification='Full GET, final origin, video/mp4, byte count and SHA-256 verified.')
    atomic(path, record)
    return record


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seq', type=int, required=True)
    p.add_argument('--parts', required=True)
    args = p.parse_args()
    for part in [int(x) for x in args.parts.split(',')]:
        print(json.dumps(verify(args.seq, part)), flush=True)
