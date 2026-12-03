"""Verify the two current podcast films for each episode against their source audio."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
import subprocess
import tempfile
from pathlib import Path

from youtube_podcasts import EXPORT, FFMPEG, PROBE, ROOT
from catalog import edition, file_hash, load, podcast_video


def verify(pair):
    seq, voice = pair
    source = edition(seq, voice)
    film = podcast_video(seq, voice)
    if not source or not film:
        raise ValueError(f'Missing current audio or film for {seq:03d} {voice}')
    media = load(source.with_suffix('.json'))
    receipt = load(film.with_suffix('.json'))
    if receipt['text_sha256'] != media['text_sha256'] or receipt['bytes'] != film.stat().st_size:
        raise ValueError(f'Podcast receipt differs from the source for {film.name}')
    probe = subprocess.check_output([PROBE, '-v', 'error', '-show_streams', '-of', 'json', str(film)])
    streams = json.loads(probe)['streams']
    if [s['codec_name'] for s in streams] != ['h264', 'aac']:
        raise ValueError(f'Unexpected streams in {film}')
    duration = float(streams[1]['duration'])
    if abs(duration - media['duration_seconds']) > 0.25:
        raise ValueError(f'Audio duration differs for {film}')
    sampled = seq in (1, 167, 333)
    if sampled:
        subprocess.run([FFMPEG,'-nostdin','-v','error','-xerror','-threads','1','-i',str(film),
                        '-map','0:v','-map','0:a','-f','null','-'], check=True)
    return dict(seq=seq, voice=voice, file=str(film.relative_to(EXPORT)), sha256=file_hash(film),
                source_audio_sha256=file_hash(source), seconds=duration, full_decode_sample=sampled)


def main():
    jobs = [(seq, voice) for seq in range(1, 334) for voice in ('female', 'male')]
    with ThreadPoolExecutor(max_workers=3) as pool:
        verified = list(pool.map(verify, jobs))
    if len({r['sha256'] for r in verified}) != len(jobs):
        raise ValueError('Different editions have identical film hashes')
    result = dict(verified_at=datetime.now(timezone.utc).isoformat(), episodes=333, editions=len(verified),
                  full_decode_samples=sum(r['full_decode_sample'] for r in verified), films=verified)
    destination = ROOT/'var/french-video-audit.json'
    with tempfile.NamedTemporaryFile(dir=destination.parent,mode='w',delete=False) as f:
        json.dump(result, f, ensure_ascii=False)
    os.replace(f.name, destination)
    print(f'Checked {len(verified)} current films and source tracks. Report: {destination}', flush=True)


if __name__ == '__main__':
    main()
