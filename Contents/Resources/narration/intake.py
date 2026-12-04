"""Local ElevenLabs Chrome intake. Never calls a provider or synthesizes narration.
Commands preserve original downloads, copy pinned evidence, and fail closed.
"""
from __future__ import annotations
import argparse
import array
import contextlib
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import queue
import threading
import shutil
import subprocess
import sys
import time
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parents[1]
MAX_JSON, MAX_SCRIPT, MAX_MEDIA = 2 * 1024**2, 1024**2, 1024**3
FLOOR = 5 * 1024**3
SCHEMA = 'sapp0-elevenlabs-web-intake-v1'
SHA = re.compile(r'[0-9a-f]{64}')

class IntakeError(ValueError):
    pass

def need(value, code):
    if not value:
        raise IntakeError(code)

def local(path):
    p = Path(path).absolute()
    need(not any(x.is_symlink() for x in (p, *p.parents)), 'SYMLINK_FORBIDDEN')
    need(p.is_file(), 'LOCAL_REGULAR_FILE_REQUIRED')
    return p

def digest(path):
    h = hashlib.sha256()
    with local(path).open('rb') as f:
        for b in iter(lambda: f.read(1024**2), b''):
            h.update(b)
    return h.hexdigest()

def ref(path, base=None):
    p = local(path)
    return dict(path=p.relative_to(base).as_posix() if base else str(p), sha256=digest(p), bytes=p.stat().st_size)

def pin(r, base=None, cap=MAX_MEDIA):
    need(isinstance(r, dict) and set(r) == {'path', 'sha256', 'bytes'}, 'REF_SCHEMA')
    need(isinstance(r['path'], str) and isinstance(r['sha256'], str) and SHA.fullmatch(r['sha256']), 'REF_IDENTITY')
    need(type(r['bytes']) is int and 0 <= r['bytes'] <= cap, 'REF_SIZE')
    p = Path(r['path'])
    if base is not None:
        need(not p.is_absolute() and '..' not in p.parts, 'REF_ESCAPE')
        p = base / p
    else:
        need(p.is_absolute(), 'ABSOLUTE_INPUT_REF_REQUIRED')
    p = local(p)
    need(p.stat().st_size == r['bytes'] and digest(p) == r['sha256'], 'REF_MISMATCH')
    return p

def read_json(p):
    p = local(p)
    need(p.stat().st_size <= MAX_JSON, 'JSON_LIMIT')
    def unique(pairs):
        d = {}
        for k, v in pairs:
            need(k not in d, 'DUPLICATE_JSON_KEY')
            d[k] = v
        return d
    def bad_constant(_):
        raise IntakeError('NONFINITE_JSON')
    return json.loads(p.read_text('utf-8'), object_pairs_hook=unique, parse_constant=bad_constant)

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def floor(p):
    need(shutil.disk_usage(p).free >= FLOOR, 'FIVE_GIB_FREE_REQUIRED')

def put(p, d):
    floor(p.parent)
    raw = (json.dumps(d, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()
    with p.open('xb') as f:
        os.chmod(p, 0o600)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    sidecar(p)
    return ref(p)

def sidecar(p):
    with Path(str(p) + '.sha256').open('x') as f:
        os.chmod(f.name, 0o600)
        f.write(digest(p) + '  ' + p.name + '\n')

def sealed(p):
    p = local(p)
    s = local(str(p) + '.sha256')
    need(s.stat().st_size < 512 and s.read_text() == digest(p) + '  ' + p.name + '\n', 'SIDECAR_MISMATCH')
    return read_json(p)

def copy_pin(r, dest, cap):
    src = pin(r, cap=cap)
    floor(dest.parent)
    h = hashlib.sha256()
    with src.open('rb') as source, dest.open('xb') as out:
        os.chmod(dest, 0o600)
        for b in iter(lambda: source.read(1024**2), b''):
            h.update(b)
            out.write(b)
        out.flush()
        os.fsync(out.fileno())
    need(h.hexdigest() == r['sha256'] and dest.stat().st_size == r['bytes'], 'COPY_CHANGED')
    pin(r, cap=cap)
    return ref(dest, dest.parent)

def keys(d, required, optional=()):
    need(isinstance(d, dict) and set(required) <= set(d) <= set(required) | set(optional), 'UNKNOWN_OR_MISSING_FIELDS')

def label(v, cap=160):
    need(isinstance(v, str) and 0 < len(v) <= cap and not any(ord(c) < 32 for c in v), 'LABEL_INVALID')
    return v

def timestamp(v):
    label(v, 80)
    need(datetime.datetime.fromisoformat(v.replace('Z', '+00:00')).utcoffset() is not None, 'TIMEZONE_REQUIRED')

def identity(d):
    need(re.fullmatch(r'[a-z][a-z0-9-]{0,63}', d['series']) is not None, 'SERIES')
    need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', d['work_id']) is not None, 'WORK_ID')
    if d['series'] == 'gen333':
        need(type(d.get('seq')) is int and 1 <= d['seq'] <= 333 and d['work_id'] == f"{d['seq']:03d}", 'SEQUENCE')
    else:
        need('seq' not in d, 'NON_SERIES_SEQUENCE_FORBIDDEN')
    need(d['use'] in ('original', 'podcast'), 'USE')
    return {k: d[k] for k in ('series', 'work_id', 'use', 'seq') if k in d}

def policy():
    sys.path.insert(0, str(HERE))
    from narration_policy import load_policy
    p = load_policy()
    return p, ref(HERE / 'governance/narration-policy.v1.json')

@contextlib.contextmanager
def claim(home, stage):
    # A crash leaves the claim; never silently replay an uncertain mutation.
    p = home / ('.' + stage + '.claim.json')
    need(not p.exists(), 'INCOMPLETE_OR_ACTIVE_STAGE_USE_NEW_ATTEMPT')
    put(p, {'stage': stage, 'pid': os.getpid(), 'created_at': now()})
    yield
    # Completed claims are retained as durable execution history.


def prepare(request_path, out):
    r = read_json(request_path)
    keys(r, ['schema', 'series', 'work_id', 'use', 'language', 'gender', 'voice_id', 'voice_name', 'script_ref', 'source_ref', 'script_approval_ref'], ['seq'])
    need(r['schema'] == 'sapp0-narration-request-v1', 'REQUEST_SCHEMA')
    ident = identity(r)
    p, pr = policy()
    need(r['language'] in p['languages'] and r['gender'] in p['genders'], 'LANGUAGE_OR_GENDER')
    label(r['voice_id'], 128)
    label(r['voice_name'])
    need(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', r['voice_id']), 'VOICE_ID')
    script = pin(r['script_ref'], cap=MAX_SCRIPT).read_text('utf-8')
    need(script.strip() and '\x00' not in script, 'SCRIPT_EMPTY_OR_NUL')
    pin(r['source_ref'], cap=MAX_SCRIPT)
    read_json(pin(r['script_approval_ref'], cap=MAX_JSON))
    out = Path(out).absolute()
    need(not any(x.is_symlink() for x in (out, *out.parents)), 'SYMLINK_FORBIDDEN')
    if out.exists():
        old = sealed(out / 'PLAN.json')
        need(old['request_sha256'] == digest(request_path), 'IDEMPOTENCY_CONFLICT')
        load_plan(out / 'PLAN.json', digest(out / 'PLAN.json'), True)
        return ref(out / 'PLAN.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    floor(out.parent)
    out.mkdir(mode=0o700)
    copies = {}
    for name, key, cap in [('script.txt', 'script_ref', MAX_SCRIPT), ('source.txt', 'source_ref', MAX_SCRIPT), ('script-approval.json', 'script_approval_ref', MAX_JSON)]:
        copies[key] = copy_pin(r[key], out / name, cap)
    copies['policy_ref'] = copy_pin(pr, out / 'policy.json', MAX_JSON)
    d = dict(schema=SCHEMA, stage='PLAN', created_at=now(), **ident, provider='elevenlabs', route='chrome_ui', language=r['language'], gender=r['gender'], voice_id=r['voice_id'], voice_name=r['voice_name'], required_plan=p['required_plan'], script_characters=len(script), input_refs={k: r[k] for k in ['script_ref', 'source_ref', 'script_approval_ref']}, **copies, policy_source_ref=pr, request_sha256=digest(request_path), credential_data_stored=False, source_text_changed=False, script_approval_semantics='PINNED_OPERATOR_APPROVAL_REQUIRES_INDEPENDENT_CONTENT_REVIEW', retrospectively_linked_web_action_allowed=True, web_language_selection_required=True)
    return put(out / 'PLAN.json', d)

def load_plan(path, sha, require_current=False):
    path = local(path)
    need(path.name == 'PLAN.json' and digest(path) == sha, 'PLAN_PIN')
    d = sealed(path)
    need(d['schema'] == SCHEMA and d['stage'] == 'PLAN' and d['provider'] == 'elevenlabs' and d['route'] == 'chrome_ui', 'PLAN_SCHEMA')
    identity(d)
    if 'web_language_selection_required' in d:
        need(d['web_language_selection_required'] is True, 'PLAN_LANGUAGE_CONTRACT')
    for key in ['script_ref', 'source_ref', 'script_approval_ref', 'policy_ref']:
        pin(d[key], path.parent, MAX_JSON)
    stored = read_json(path.parent / d['policy_ref']['path'])
    need(stored['provider'] == 'elevenlabs' and stored['route'] == 'chrome_ui' and stored['silent_fallback'] is False and stored['credentials_persisted'] is False, 'POLICY_SNAPSHOT')
    need(d['language'] in stored['languages'] and d['gender'] in stored['genders'] and d['required_plan'] == stored['required_plan'], 'POLICY_ASSIGNMENT')
    if require_current:
        _, pr = policy()
        need(pr['sha256'] == d['policy_ref']['sha256'], 'POLICY_CHANGED_REPREPARE_REQUIRED')
    return path, d

def evidence(refs, archived=None, home=None):
    need(isinstance(refs, list) and 1 <= len(refs) <= 20, 'EVIDENCE_REQUIRED')
    if archived is None:
        for r in refs:
            pin(r, cap=32 * 1024**2)
    else:
        need(len(archived) == len(refs), 'EVIDENCE_COPY_COUNT')
        for old, new in zip(refs, archived):
            need(old['sha256'] == new['sha256'] and old['bytes'] == new['bytes'], 'EVIDENCE_COPY_BINDING')
            pin(new, home, 32 * 1024**2)

def web_receipt(d, plan, audio_sha, archived=None, home=None):
    keys(d, ['schema', 'provider', 'route', 'observed_at', 'observer', 'page_url', 'script_sha256', 'voice_id', 'voice_name', 'language', 'gender', 'plan_name', 'available_characters', 'generation_completed', 'download_clicked', 'downloaded_file_sha256', 'evidence_refs'], ['generation_id', 'usage_unit', 'language_override'])
    need(d['schema'] == 'sapp0-elevenlabs-web-observation-v1', 'WEB_SCHEMA')
    need(d['provider'] == 'elevenlabs' and d['route'] == 'chrome_ui', 'WEB_PROVIDER')
    parsed = urlparse(d['page_url'])
    need(parsed.scheme == 'https' and parsed.hostname in ('elevenlabs.io', 'www.elevenlabs.io') and not parsed.query and not parsed.fragment and not parsed.username and not parsed.password and parsed.port in (None, 443), 'WEB_URL')
    for k in ['voice_id', 'voice_name', 'language', 'gender']:
        need(d[k] == plan[k], 'WEB_SELECTION_MISMATCH')
    need(d['script_sha256'] == plan['script_ref']['sha256'] and d['downloaded_file_sha256'] == audio_sha, 'WEB_SCRIPT_OR_AUDIO_MISMATCH')
    need(d['plan_name'] == plan['required_plan'], 'PLAN_EVIDENCE')
    need(type(d['available_characters']) is int and d['available_characters'] >= 0, 'OBSERVED_QUOTA_REQUIRED')
    need(d.get('usage_unit', 'characters') in ('characters', 'credits'), 'USAGE_UNIT')
    need(d['generation_completed'] is True and d['download_clicked'] is True, 'WEB_COMPLETION_UNOBSERVED')
    label(d['observer'])
    timestamp(d['observed_at'])
    if 'generation_id' in d:
        label(d['generation_id'])
    evidence(d['evidence_refs'], archived, home)
    if plan.get('web_language_selection_required') is True:
        need('language_override' in d, 'LANGUAGE_SELECTION_EVIDENCE_REQUIRED_BY_PLAN')
    if 'language_override' in d:
        override = d['language_override']
        keys(override, ['status', 'language', 'evidence_refs'], ['actual_language', 'actual_language_evidence_refs'])
        need(override['status'] in ('SELECTED', 'AUTO', 'UNAVAILABLE'), 'LANGUAGE_OVERRIDE_STATUS')
        def observed_refs(refs):
            need(isinstance(refs, list) and refs and all(r in d['evidence_refs'] for r in refs), 'LANGUAGE_OVERRIDE_EVIDENCE_NOT_ARCHIVED')
        observed_refs(override['evidence_refs'])
        if override['status'] == 'SELECTED':
            need(override['language'] == plan['language'], 'LANGUAGE_OVERRIDE_CONFLICT')
        else:
            need(override['language'] is None, 'UNAVAILABLE_OVERRIDE_CANNOT_ASSERT_SELECTION')
            need('actual_language' in override and 'actual_language_evidence_refs' in override, 'ACTUAL_LANGUAGE_RECOGNITION_REQUIRED')
        if 'actual_language' in override or 'actual_language_evidence_refs' in override:
            need(override.get('actual_language') == plan['language'], 'RECOGNIZED_LANGUAGE_CONFLICT')
            observed_refs(override.get('actual_language_evidence_refs'))

def tool(name):
    p = shutil.which(name)
    need(p is not None, 'MEDIA_TOOL_MISSING')
    return str(local(Path(p).resolve(strict=True)))

def decode(path):
    probe = subprocess.run([tool('ffprobe'), '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)], capture_output=True, timeout=30, check=True)
    need(len(probe.stdout) <= MAX_JSON, 'PROBE_LIMIT')
    meta = json.loads(probe.stdout)
    streams = [s for s in meta['streams'] if s.get('codec_type') == 'audio']
    need(len(streams) == 1 and not any(s.get('codec_type') == 'video' for s in meta['streams']), 'ONE_AUDIO_STREAM_REQUIRED')
    seconds = float(meta['format']['duration'])
    need(math.isfinite(seconds) and 0 < seconds <= 1800, 'DURATION_LIMIT')
    command = [tool('ffmpeg'), '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-i', str(path), '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 'f32le', 'pipe:1']
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    channel = queue.Queue(maxsize=8)
    stopped = threading.Event()
    def pump(pipe, kind):
        try:
            while not stopped.is_set():
                b = pipe.read(65536)
                while not stopped.is_set():
                    try:
                        channel.put((kind, b), timeout=.2)
                        break
                    except queue.Full:
                        continue
                if not b:
                    return
        except (OSError, ValueError):
            return
    workers = [threading.Thread(target=pump, args=(pipe, kind), daemon=True) for pipe, kind in ((proc.stdout, 'audio'), (proc.stderr, 'error'))]
    for worker in workers:
        worker.start()
    start, carry, total, nonzero, energy, peak, h, error = time.monotonic(), b'', 0, 0, 0.0, 0.0, hashlib.sha256(), b''
    try:
        closed = set()
        while len(closed) < 2:
            need(time.monotonic() - start < 180, 'DECODE_TIMEOUT')
            try:
                kind, b = channel.get(timeout=.5)
            except queue.Empty:
                continue
            if not b:
                closed.add(kind)
                continue
            if kind == 'error':
                error += b
                need(len(error) <= 65536, 'DECODE_ERROR_LIMIT')
                continue
            h.update(b)
            carry += b
            n = len(carry) // 4 * 4
            values = array.array('f')
            values.frombytes(carry[:n])
            carry = carry[n:]
            if sys.byteorder != 'little':
                values.byteswap()
            total += len(values)
            need(total <= 1801 * 16000, 'DECODE_FRAME_LIMIT')
            for v in values:
                need(math.isfinite(v), 'NONFINITE_AUDIO')
                energy += v * v
                peak = max(peak, abs(v))
                nonzero += v != 0
        need(proc.wait(timeout=5) == 0 and not error and not carry, 'DECODE_FAILED')
        need(total > 0 and nonzero > 0 and energy > 0, 'SILENT_AUDIO')
        return dict(full_decode_verified=True, duration_seconds=seconds, codec=streams[0].get('codec_name'), original_sample_rate=int(streams[0]['sample_rate']), original_channels=streams[0]['channels'], analysis_format='mono_f32le_16000Hz_only_for_signal_check', analysis_pcm_sha256=h.hexdigest(), analysis_frames=total, analysis_rms=math.sqrt(energy / total), analysis_peak=peak, analysis_nonzero_frames=nonzero, tools={n: ref(tool(n)) for n in ('ffmpeg', 'ffprobe')}, playback_observed=False, voice_identity_verified=False, source_correspondence_verified=False)
    finally:
        stopped.set()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        for worker in workers:
            worker.join(timeout=2)
        proc.stdout.close()
        proc.stderr.close()

def archive_evidence(refs, home, name):
    folder = home / name
    folder.mkdir(mode=0o700)
    copies = []
    for i, r in enumerate(refs):
        dest = folder / f'{i:03}-{r["sha256"]}.evidence'
        copy_pin(r, dest, 32 * 1024**2)
        copies.append(ref(dest, home))
    return copies

def ingest(plan_path, plan_sha, download, download_sha, web_path, web_sha):
    plan_path, p = load_plan(plan_path, plan_sha, True)
    home = plan_path.parent
    need(digest(web_path) == web_sha, 'WEB_PIN')
    wr = read_json(web_path)
    download = local(download)
    need(digest(download) == download_sha and 0 < download.stat().st_size <= MAX_MEDIA, 'DOWNLOAD_PIN_OR_LIMIT')
    web_receipt(wr, p, download_sha)
    target = home / 'IMPORTED.json'
    if target.exists():
        old = sealed(target)
        need(old['audio_ref']['sha256'] == download_sha and old['web_observation_ref']['sha256'] == web_sha, 'IDEMPOTENCY_CONFLICT')
        verify(home)
        return ref(target)
    need(download.suffix.lower() in ('.mp3', '.wav', '.m4a', '.flac', '.ogg', '.opus'), 'AUDIO_EXTENSION')
    with claim(home, 'import'):
        audio = home / ('audio' + download.suffix.lower())
        copied = copy_pin(ref(download), audio, MAX_MEDIA)
        qc = decode(audio)
        refs = archive_evidence(wr['evidence_refs'], home, 'web-evidence')
        webcopy = copy_pin(ref(web_path), home / 'WEB_OBSERVATION.json', MAX_JSON)
        d = dict(schema=SCHEMA, stage='IMPORTED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW', created_at=now(), plan_ref=ref(plan_path, home), audio_ref=copied, download_origin_ref=ref(download), web_observation_ref=webcopy, web_evidence_refs=refs, media_checks=qc, provider='elevenlabs', route='chrome_ui', content_approved=False, render_ready=False, publication_ready=False, quota_observed=True, credentials_persisted=False)
        return put(target, d)

def validate_playback(o, imp, archived=None, home=None):
    keys(o, ['schema', 'audio_sha256', 'observer', 'observed_at', 'player', 'played_intervals_seconds', 'audible_audio_observed', 'observation_method', 'output_signal_observed', 'evidence_refs'])
    need(o['schema'] == 'sapp0-actual-playback-observation-v1' and o['audio_sha256'] == imp['audio_ref']['sha256'], 'PLAYBACK_AUDIO')
    label(o['observer'])
    label(o['player'])
    timestamp(o['observed_at'])
    need(o['observation_method'] in ('DIRECT_LISTENING', 'INSTRUMENTED_OUTPUT_WITH_ASR') and o['output_signal_observed'] is True, 'PLAYBACK_UNOBSERVED')
    need(o['audible_audio_observed'] is (o['observation_method'] == 'DIRECT_LISTENING'), 'NO_INFERRED_LISTENING')
    spans = o['played_intervals_seconds']
    need(isinstance(spans, list) and 1 <= len(spans) <= 100, 'PLAYBACK_INTERVALS')
    prev = 0
    for span in spans:
        need(isinstance(span, list) and len(span) == 2 and all(type(v) in (int, float) and math.isfinite(v) for v in span), 'PLAYBACK_RANGE')
        a, b = span
        need(0 <= prev <= a < b <= imp['media_checks']['duration_seconds'] + .05, 'PLAYBACK_RANGE')
        prev = b
    evidence(o['evidence_refs'], archived, home)
    return spans

def playback(import_path, import_sha, observation_path, observation_sha):
    imp = local(import_path)
    need(imp.name in ('IMPORTED.json', 'DERIVED.json') and digest(imp) == import_sha, 'IMPORT_PIN')
    home, d = imp.parent, sealed(imp)
    verify(home)
    need(digest(observation_path) == observation_sha, 'PLAYBACK_PIN')
    o = read_json(observation_path)
    spans = validate_playback(o, d)
    target = home / 'PLAYBACK.json'
    if target.exists():
        need(sealed(target)['observation_ref']['sha256'] == observation_sha, 'IDEMPOTENCY_CONFLICT')
        return ref(target)
    with claim(home, 'playback'):
        refs = archive_evidence(o['evidence_refs'], home, 'playback-evidence')
        ob = copy_pin(ref(observation_path), home / 'PLAYBACK_OBSERVATION.json', MAX_JSON)
        return put(target, dict(schema=SCHEMA, stage='PLAYBACK_OBSERVED_AWAITING_CONTENT_REVIEW', created_at=now(), import_ref=ref(imp, home), audio_ref=d['audio_ref'], observation_ref=ob, evidence_refs=refs, played_intervals_seconds=spans, full_playback_claimed=False, content_approved=False, render_ready=False, publication_ready=False))

def verify(home):
    home = Path(home).absolute()
    plan = home / 'PLAN.json'
    _, p = load_plan(plan, digest(plan))
    result = dict(**identity(p), provider=p['provider'], route=p['route'], voice_id=p['voice_id'], voice_name=p['voice_name'], gender=p['gender'], language=p['language'], stage='PLANNED', content_approved=False, render_ready=False, publication_ready=False, plan_ref=ref(plan))
    imp = home / 'IMPORTED.json'
    derived = home / 'DERIVED.json'
    need(not (imp.exists() and derived.exists()), 'AMBIGUOUS_MEDIA_PROVENANCE')
    if derived.exists():
        from compose import verify_derived
        d, derived_state = verify_derived(home, p)
        result.update(derived_state)
        imp = derived
    elif imp.exists():
        d = sealed(imp)
        need(d['schema'] == SCHEMA and d['stage'] == 'IMPORTED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW' and d['plan_ref'] == ref(plan, home), 'IMPORT_PLAN_BINDING')
        audio = pin(d['audio_ref'], home)
        wr = read_json(pin(d['web_observation_ref'], home, MAX_JSON))
        web_receipt(wr, p, d['audio_ref']['sha256'], d['web_evidence_refs'], home)
        need(d['download_origin_ref']['sha256'] == d['audio_ref']['sha256'] and d['download_origin_ref']['bytes'] == d['audio_ref']['bytes'], 'ORIGINAL_DOWNLOAD_BINDING')
        qc = d['media_checks']
        need(qc['full_decode_verified'] is True and 0 < qc['duration_seconds'] <= 1800 and qc['analysis_nonzero_frames'] > 0, 'DECODE_RECEIPT')
        need(d['content_approved'] is False and d['render_ready'] is False and d['publication_ready'] is False, 'IMPORT_CANNOT_SELF_APPROVE')
        result.update(stage=d['stage'], audio_ref=ref(audio), original_download_ref=d['download_origin_ref'], import_ref=ref(imp), web_observation_ref=ref(home / d['web_observation_ref']['path']), media_checks=qc, duration_seconds=qc['duration_seconds'], language_override_status=wr.get('language_override', {}).get('status', 'HISTORICALLY_UNRECORDED'), observed_language_override=wr.get('language_override', {}).get('language'), actual_language_observed=wr.get('language_override', {}).get('actual_language'))
    play = home / 'PLAYBACK.json'
    if play.exists():
        pd = sealed(play)
        need(imp.exists() and pd['schema'] == SCHEMA and pd['stage'] == 'PLAYBACK_OBSERVED_AWAITING_CONTENT_REVIEW' and pd['import_ref'] == ref(imp, home) and pd['audio_ref'] == d['audio_ref'], 'PLAYBACK_BINDING')
        o = read_json(pin(pd['observation_ref'], home, MAX_JSON))
        spans = validate_playback(o, d, pd['evidence_refs'], home)
        need(spans == pd['played_intervals_seconds'] and pd['content_approved'] is False and pd['render_ready'] is False, 'PLAYBACK_CANNOT_SELF_APPROVE')
        result.update(stage=pd['stage'], playback_observed=True, playback_ref=ref(play), playback_observation_ref=ref(home / pd['observation_ref']['path']), played_intervals_seconds=spans, playback_observation_method=o['observation_method'], human_or_model_listening_claimed=o['observation_method'] == 'DIRECT_LISTENING')
    accepted = home / 'ACCEPTED.json'
    if accepted.exists():
        from review import verify_acceptance
        result.update(verify_acceptance(home, result))
    return result

def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    a = sub.add_parser('prepare')
    a.add_argument('--request', required=True)
    a.add_argument('--out', required=True)
    a = sub.add_parser('ingest')
    for k in ['plan', 'plan-sha256', 'download', 'download-sha256', 'web-receipt', 'web-receipt-sha256']:
        a.add_argument('--' + k, required=True)
    a = sub.add_parser('record-playback')
    for k in ['import-receipt', 'import-sha256', 'observation', 'observation-sha256']:
        a.add_argument('--' + k, required=True)
    a = sub.add_parser('verify')
    a.add_argument('--attempt', required=True)
    a = sub.add_parser('accept')
    a.add_argument('--attempt', required=True)
    a.add_argument('--review', required=True)
    a.add_argument('--review-sha256', required=True)
    a = p.parse_args()
    try:
        if a.command == 'prepare':
            r = prepare(a.request, a.out)
        elif a.command == 'ingest':
            r = ingest(a.plan, a.plan_sha256, a.download, a.download_sha256, a.web_receipt, a.web_receipt_sha256)
        elif a.command == 'record-playback':
            r = playback(a.import_receipt, a.import_sha256, a.observation, a.observation_sha256)
        elif a.command == 'accept':
            from review import accept
            r = accept(a.attempt, a.review, a.review_sha256)
        else:
            r = verify(a.attempt)
        print(json.dumps(r, ensure_ascii=False))
    except (IntakeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as e:
        # Do not relay untrusted provider text, file contents, secrets or decoder logs.
        print(json.dumps(dict(error=type(e).__name__, code=str(e) if isinstance(e, IntakeError) else 'LOCAL_OPERATION_FAILED')), file=sys.stderr)
        raise SystemExit(2)

if __name__ == '__main__':
    main()
