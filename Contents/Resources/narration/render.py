"""Render reviewed provider-native audio without any legacy voice/capture fiction.
A completed encode still needs independent encoded-media review before delivery.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
from intake import (need, digest, local, tool, ref, pin, sealed, put, sidecar, floor,
                    copy_pin, verify, now, IntakeError, MAX_JSON)
from review import load_files, captions

HERE = Path(__file__).resolve().parent
OVERLAY_SOURCE_SHA = '9160b88606e5fbee84bb802233c0ea37ff283e9f467184c0ed25eb5477f05c99'
OVERLAY_BINARY_SHA = 'be4d81e296987a34a46bcb8956a6ee58aaf27cff29aff401852572f185127b4f'


def write(path, text):
    floor(path.parent)
    with path.open('x', encoding='utf-8') as f:
        os.chmod(path, 0o600)
        f.write(text)
    sidecar(path)


def srt_time(t):
    ms = round(t * 1000)
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'


def caption_tracks(display_language):
    return [('en', 'original')] if display_language == 'en' else [(display_language, 'original'), ('en', 'english'), ('bilingual', 'bilingual')]


def parallel_credit(spec, cues, files):
    start = spec['credit_display_range'][0]
    first = next((c for c in cues if c['display_range'][0] == start), None)
    need(first is not None and files.get('english'), 'PARALLEL_CREDIT_BOUNDARY_UNMAPPED')
    text = files['english'][first['english_range'][0]:cues[-1]['english_range'][1]].strip()
    original = spec['credit_line'] + '\n' + spec['no_endorsement_line']
    return None if ' '.join(text.split()) == ' '.join(original.split()) else text


def make_events(spec, cues, seconds, language, english_credit=None):
    end_card = seconds - 8
    need(end_card > 0, 'AUDIO_TOO_SHORT_FOR_CREDIT')
    bounds = sorted({0, seconds, min(5, seconds), end_card, *[v for c in cues for v in (c['start'], min(c['end'], seconds))]})
    result = []
    for a, b in zip(bounds, bounds[1:]):
        if b - a < .0001:
            continue
        middle = (a + b) / 2
        blocks = []
        if middle < 5:
            title = spec['title'] if language == 'en' else spec['title'] + '\n' + spec['title_english']
            blocks.append(dict(text=title, x=70, y=40, width=1780, height=180, font_size=48))
        cue = next((c for c in cues if c['start'] <= middle < c['end']), None)
        if middle < end_card and cue:
            blocks.append(dict(text=cue['original'] if language == 'en' else cue['bilingual'], x=70, y=770, width=1780, height=250, font_size=36))
        if middle >= end_card:
            card = spec['credit_line'] + '\n' + spec['no_endorsement_line']
            if english_credit:
                card += '\n' + english_credit
            blocks.append(dict(text=card, x=70, y=825, width=1780, height=215, font_size=28))
        result.append(dict(start=a, end=b, blocks=blocks))
    return result


def render(attempt, output, encoder='libx264'):
    need(encoder in ('libx264', 'h264_videotoolbox'), 'ENCODER')
    home, out = Path(attempt).absolute(), Path(output).absolute()
    state = verify(home)
    need(state['render_ready'] is True, 'REVIEWED_RENDER_INPUT_REQUIRED')
    need(not out.exists() and not any(p.is_symlink() for p in (out, *out.parents)), 'CREATE_ONCE_OUTPUT')
    need(out.parent.is_dir(), 'OUTPUT_PARENT')
    floor(out.parent)
    p, accepted = sealed(home / 'PLAN.json'), sealed(home / 'ACCEPTED.json')
    review = sealed(home / 'ACCEPTED.json')
    content = json.loads(pin(review['review_ref'], home, MAX_JSON).read_text('utf-8'))
    files = load_files(content, home, p, accepted['files'])
    cues = captions(files['caption'], p, state['audio_ref'], state['duration_seconds'], files)
    display_language = files['caption'].get('display_language', p['language'])
    spec, seconds = files['render_spec'], state['duration_seconds']
    renderer, source = HERE / 'render_overlay', HERE / 'render_overlay.swift'
    need(digest(renderer) == OVERLAY_BINARY_SHA and digest(source) == OVERLAY_SOURCE_SHA, 'RENDERER_PIN')
    ffmpeg, ffprobe = tool('ffmpeg'), tool('ffprobe')
    snapshots = [ref(HERE / 'intake.py'), ref(HERE / 'review.py'), ref(Path(__file__).absolute()), ref(renderer), ref(source), ref(ffmpeg), ref(ffprobe)]
    font = Path('/System/Library/Fonts/Supplemental/Arial Unicode.ttf')
    need(font.is_file(), 'RENDER_FONT_REQUIRED')
    snapshots.append(ref(font))
    out.mkdir(mode=0o700)
    (out / 'overlays').mkdir(mode=0o700)
    # Immutable input references are rechecked; original web audio is copied without edits.
    original_audio = state['audio_ref']
    audio = out / ('narration' + Path(original_audio['path']).suffix.lower())
    copy_pin(original_audio, audio, 1024**3)
    picture = out / ('portrait' + Path(files['image_ref']['path']).suffix.lower())
    copy_pin(files['image_ref'], picture, 32 * 1024**2)
    put(out / 'CUES.json', {'schema': 'sapp0-render-cues-v1', 'cues': cues})
    subtitle_paths = []
    fields = caption_tracks(display_language)
    for language, field in fields:
        path = out / (language + '.srt')
        write(path, ''.join(f'{i}\n{srt_time(c["start"])} --> {srt_time(c["end"])}\n{c[field]}\n\n' for i, c in enumerate(cues, 1)))
        subtitle_paths.append(path)
    english_credit = parallel_credit(spec, cues, files) if display_language != p['language'] and display_language != 'en' else None
    events = make_events(spec, cues, seconds, display_language, english_credit)
    timeline, cache, measurements = [], {}, []
    for event in events:
        encoded = json.dumps({'blocks': event['blocks']}, sort_keys=True, ensure_ascii=False)
        key = hashlib.sha256(encoded.encode()).hexdigest()
        if key not in cache:
            stem = f'{len(cache):04}'
            plan, png = out / 'overlays' / (stem + '.json'), out / 'overlays' / (stem + '.png')
            write(plan, encoded)
            result = subprocess.run([str(renderer), str(plan), str(png)], capture_output=True, timeout=30)
            need(result.returncode == 0 and len(result.stdout) <= MAX_JSON, 'OVERLAY_FAILED')
            measurements.append(dict(spec=ref(plan, out), image=ref(png, out), measurements=json.loads(result.stdout)))
            cache[key] = png.name
        timeline.append(f"file 'overlays/{cache[key]}'\nduration {event['end']-event['start']:.9f}\n")
    timeline.append(f"file 'overlays/{cache[key]}'\n")
    write(out / 'overlay.ffconcat', 'ffconcat version 1.0\n' + ''.join(timeline))
    put(out / 'RENDER_PLAN.json', dict(schema='sapp0-reviewed-provider-render-v1', acceptance_ref=state['acceptance_ref'], provider='elevenlabs', route='chrome_ui', voice_id=p['voice_id'], voice_name=p['voice_name'], language=p['language'], display_language=display_language, caption_languages=[x[0] for x in fields], gender=p['gender'], resolution=[1920, 1080], fps=24, events=events, measurements=measurements, source_audio_modified=False))
    target = out / 'video.mp4'
    argv = [ffmpeg, '-hide_banner', '-nostdin', '-n', '-v', 'error', '-loop', '1', '-framerate', '24', '-i', picture.name, '-i', audio.name, '-f', 'concat', '-safe', '0', '-i', 'overlay.ffconcat', '-filter_complex', '[0:v]scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[base];[2:v]fps=24,format=rgba[caption];[base][caption]overlay=0:0:shortest=0:eof_action=repeat,format=yuv420p[v]', '-map', '[v]', '-map', '1:a:0', '-c:v', encoder]
    argv += ['-preset', 'veryfast', '-tune', 'stillimage', '-crf', '20', '-threads', '2'] if encoder == 'libx264' else ['-b:v', '3500k']
    argv += ['-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-r', '24', '-t', f'{seconds:.9f}', '-movflags', '+faststart', target.name]
    put(out / 'ENCODE_COMMAND.json', {'argv': argv, 'cwd': str(out), 'ffmpeg': ref(ffmpeg)})
    with (out / 'encode.log').open('xb') as log:
        result = subprocess.run(argv, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=3600)
    need(result.returncode == 0, 'ENCODE_FAILED')
    probe = subprocess.run([ffprobe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(target)], capture_output=True, check=True, timeout=60)
    media = json.loads(probe.stdout)
    videos = [s for s in media['streams'] if s['codec_type'] == 'video']
    audios = [s for s in media['streams'] if s['codec_type'] == 'audio']
    need(len(videos) == 1 and videos[0]['codec_name'] == 'h264' and (videos[0]['width'], videos[0]['height']) == (1920, 1080), 'VIDEO_FORMAT')
    need(len(audios) == 1 and audios[0]['codec_name'] == 'aac' and abs(float(media['format']['duration']) - seconds) < .15, 'AUDIO_FORMAT_OR_DURATION')
    with (out / 'decode.log').open('xb') as log:
        result = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-i', str(target), '-map', '0:v', '-map', '0:a', '-f', 'null', '-'], stdout=log, stderr=subprocess.STDOUT, timeout=3600)
    need(result.returncode == 0, 'ENCODED_FULL_DECODE_FAILED')
    need(verify(home) == state, 'ACCEPTED_INPUT_CHANGED')
    for r in snapshots + [original_audio, files['image_ref']]:
        pin(r)
    sidecar(target)
    put(out / 'FFPROBE.json', media)
    receipt = dict(schema='sapp0-elevenlabs-render-receipt-v1', created_at=now(), **{k: state[k] for k in ['series', 'work_id', 'use', 'provider', 'route', 'voice_id', 'voice_name', 'language', 'gender']}, stage='ENCODED_AWAITING_INDEPENDENT_MEDIA_REVIEW', acceptance_ref=state['acceptance_ref'], source_audio_ref=original_audio, video_ref=ref(target, out), audio_ref=ref(audio, out), captions=[ref(x, out) for x in subtitle_paths], cue_ref=ref(out / 'CUES.json', out), render_plan_ref=ref(out / 'RENDER_PLAN.json', out), tools=snapshots, duration_seconds=float(media['format']['duration']), full_decode_verified=True, independent_encoded_media_reviewed=False, publication_ready=False, source_audio_modified=False, qualifications=state['qualifications'])
    if 'seq' in state:
        receipt['seq'] = state['seq']
    receipt['display_language'] = display_language
    receipt['caption_languages'] = [x[0] for x in fields]
    return put(out / 'MEDIA_RECEIPT.json', receipt)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--attempt', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--encoder', choices=['libx264', 'h264_videotoolbox'], default='libx264')
    a = p.parse_args()
    try:
        print(json.dumps(render(a.attempt, a.output, a.encoder)))
    except (IntakeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print(json.dumps({'error': type(e).__name__, 'code': str(e) if isinstance(e, IntakeError) else 'LOCAL_RENDER_FAILED'}))
        raise SystemExit(2)

if __name__ == '__main__':
    main()
