"""Compare a single player's capture with its source and export audio for independent ASR."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.signal import correlate


def file_ref(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return {'path': str(path.resolve()), 'sha256': digest.hexdigest(), 'bytes': path.stat().st_size}


def mono(path, rate):
    result = subprocess.check_output(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path),
                                      '-ar', str(rate), '-ac', '1', '-f', 'f32le', 'pipe:1'])
    return np.frombuffer(result, dtype='<f4').astype('d')


def compare(source, directory):
    rate = 8000
    played = directory / 'player-output.caf'
    player = directory / 'player.json'
    meta = json.loads(player.read_bytes())
    if meta['source_file'] != source.name or meta['completion_callback'] != 'dataPlayedBack':
        raise ValueError('The playback report does not match the source')
    original, captured = mono(source, rate), mono(played, rate)
    if abs(len(original) / rate - meta['source_seconds']) > 0.12:
        raise ValueError('Decoded and reported source durations differ')
    if not 0 <= (len(captured) - len(original)) / rate < 2:
        raise ValueError('Capture duration or negotiated output sample rate differs')
    anchor_end = min(5 * rate, len(original))
    anchor_start = min(rate, anchor_end // 4)
    anchor = original[anchor_start:anchor_end]
    if not anchor.size or np.max(np.abs(anchor)) < 1e-6:
        raise ValueError('No audio anchor near the start')
    search = captured[:anchor_end + 2 * rate]
    delay = int(np.argmax(correlate(search, anchor, mode='valid', method='fft'))) - anchor_start
    windows = []
    for start in range(0, len(original), 4 * rate):
        end = min(start + 4 * rate, len(original))
        reference = original[start:end]
        if end - start < rate // 10 and windows:
            break
        low = max(0, start + delay - 320)
        high = min(len(captured), end + delay + 320)
        nearby = captured[low:high]
        if nearby.size < reference.size:
            raise ValueError('Captured audio is shorter than the requested comparison')
        offset = int(np.argmax(correlate(nearby, reference, mode='valid', method='fft')))
        pair = nearby[offset:offset + reference.size]
        norm = np.linalg.norm(reference) * np.linalg.norm(pair)
        if norm == 0:
            raise ValueError('A correlation window contains no comparable signal')
        windows.append({'start': start / rate, 'end': end / rate,
                        'correlation': round(float(np.dot(pair, reference) / norm), 6)})
    minimum = min(w['correlation'] for w in windows)
    report = {'method': 'Time-aligned four-second normalized correlations at mono 8 kHz',
              'source': file_ref(source), 'mixer_output': file_ref(played), 'player': file_ref(player),
              'output_offset_seconds': delay / rate, 'minimum_correlation': minimum,
              'source_seconds': len(original) / rate, 'covered_seconds': windows[-1]['end'],
              'output_matches_source': minimum >= 0.97, 'windows': windows}
    with (directory / 'output-comparison.json').open('x') as out:
        json.dump(report, out, indent=2)
    if not report['output_matches_source']:
        raise ValueError('Captured output differs from the source; inspect the report')
    for name, codec in [('asr-mono.wav', 'pcm_f32le'), ('captured-speech.flac', 'flac')]:
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-n', '-i', str(played), '-ar', '16000',
                        '-ac', '1', '-c:a', codec, str(directory / name)], check=True)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('playback_directory', type=Path)
    args = parser.parse_args()
    verified = compare(args.source.resolve(), args.playback_directory.resolve())
    print(json.dumps({key: verified[key] for key in ('covered_seconds', 'minimum_correlation')}))
