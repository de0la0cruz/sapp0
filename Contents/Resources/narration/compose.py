"""Import an exact native-PCM composition from separately proven web downloads.
No synthesis, resampling, gain, crossfade, silence, or original-download claim.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from intake import (SCHEMA, MAX_JSON, MAX_MEDIA, need, keys, label, pin, ref, digest,
                    read_json, sealed, put, copy_pin, claim, load_plan, identity,
                    tool, decode, now, floor, verify, IntakeError)


def raw_decode(audio, target, rate, channels):
    with target.open('xb') as out, (target.parent / (target.name + '.log')).open('xb') as log:
        r = subprocess.run([tool('ffmpeg'), '-v', 'error', '-nostdin', '-xerror', '-i', str(audio), '-map', '0:a:0', '-c:a', 'pcm_f32le', '-f', 'f32le', 'pipe:1'], stdout=out, stderr=log, timeout=180)
    need(r.returncode == 0 and target.stat().st_size > 0 and target.stat().st_size <= MAX_MEDIA and target.stat().st_size % (4 * channels) == 0, 'NATIVE_DECODE_FAILED')
    return target.stat().st_size // (4 * channels)


def compare_pieces(parents, output, pieces, channels):
    cursor, block = 0, 4 * channels
    with output.open('rb') as actual:
        for piece in pieces:
            keys(piece, ['parent_index', 'parent_frames', 'output_frames', 'script_range'])
            i = piece['parent_index']
            need(type(i) is int and 0 <= i < len(parents), 'COMPOSITION_PARENT_INDEX')
            lo, hi = piece['parent_frames']
            need(type(lo) is int and type(hi) is int and 0 <= lo < hi <= parents[i].stat().st_size // block, 'COMPOSITION_PARENT_RANGE')
            need(piece['output_frames'] == [cursor, cursor + hi - lo], 'COMPOSITION_OUTPUT_RANGE')
            remaining = (hi - lo) * block
            with parents[i].open('rb') as source:
                source.seek(lo * block)
                while remaining:
                    n = min(remaining, 1024**2)
                    expected = source.read(n)
                    need(len(expected) == n and actual.read(n) == expected, 'COMPOSITION_PCM_MISMATCH')
                    remaining -= n
            cursor += hi - lo
        need(actual.read(1) == b'', 'COMPOSITION_EXTRA_OUTPUT')
    return cursor


def parent_state(row, plan):
    keys(row, ['import_ref', 'model_name', 'model_observation_ref'])
    imp = pin(row['import_ref'], cap=MAX_JSON)
    need(imp.name == 'IMPORTED.json', 'ONLY_ORIGINAL_WEB_PARENTS_ALLOWED')
    state = verify(imp.parent)
    p = sealed(imp.parent / 'PLAN.json')
    need(identity(p) == identity(plan) and p['source_ref']['sha256'] == plan['source_ref']['sha256'], 'COMPOSITION_SOURCE_IDENTITY')
    for key in ['provider', 'route', 'voice_id', 'voice_name', 'language', 'gender']:
        need(p[key] == plan[key], 'COMPOSITION_VOICE_OR_LANGUAGE_MISMATCH')
    d = sealed(imp)
    need(row['model_observation_ref'] == ref(imp.parent / d['web_observation_ref']['path']), 'MODEL_WEB_REFERENCE')
    label(row['model_name'])
    found = []
    for evidence_ref in d['web_evidence_refs']:
        ep = pin(evidence_ref, imp.parent, 32 * 1024**2)
        try:
            e = read_json(ep)
        except (ValueError, UnicodeError):
            continue
        if isinstance(e, dict) and e.get('model') == row['model_name'] and e.get('download', {}).get('sha256') == d['audio_ref']['sha256']:
            found.append(ref(ep))
    need(found, 'MODEL_AND_NATIVE_DOWNLOAD_NOT_BOUND')
    return imp, p, d, state, found


def archive_parent(imp, plan, imported, destination):
    destination.mkdir(mode=0o700)
    names = {'PLAN.json', 'PLAN.json.sha256', 'IMPORTED.json', 'IMPORTED.json.sha256'}
    for key in ['script_ref', 'source_ref', 'script_approval_ref', 'policy_ref']:
        names.add(plan[key]['path'])
    for key in ['audio_ref', 'web_observation_ref']:
        names.add(imported[key]['path'])
    names.update(r['path'] for r in imported['web_evidence_refs'])
    for name in sorted(names):
        source = imp.parent / name
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        copy_pin(ref(source), target, MAX_MEDIA)
    verify(destination)
    return ref(destination / 'IMPORTED.json', destination.parent.parent)


def ingest_derived(plan_path, plan_sha, composition_path, composition_sha):
    pp, plan = load_plan(plan_path, plan_sha, True)
    home = pp.parent
    need(digest(composition_path) == composition_sha, 'COMPOSITION_PIN')
    c = read_json(composition_path)
    keys(c, ['schema', 'source_script_ref', 'parents', 'pieces', 'audio_ref', 'sample_rate', 'channels', 'frames', 'pcm_encoding', 'exact_pcm_concatenation', 'no_resampling', 'no_gain_change', 'no_crossfade', 'no_synthetic_silence', 'joins', 'full_source_correspondence_review_pending', 'models_differ', 'same_observed_voice_id', 'original_web_download_claimed', 'code_ref'])
    need(c['schema'] == 'sapp0-native-provider-composition-v1' and c['pcm_encoding'] == 'IEEE_FLOAT32_LE', 'COMPOSITION_SCHEMA')
    need(c['source_script_ref']['sha256'] == plan['script_ref']['sha256'], 'COMPOSITION_SCRIPT')
    pin(c['source_script_ref'], cap=MAX_JSON)
    pin(c['code_ref'], cap=MAX_JSON)
    for key in ['exact_pcm_concatenation', 'no_resampling', 'no_gain_change', 'no_crossfade', 'no_synthetic_silence']:
        need(c[key] is True, 'UNSUPPORTED_AUDIO_TRANSFORM')
    need(c['original_web_download_claimed'] is False and c['same_observed_voice_id'] == plan['voice_id'], 'DERIVED_PROVENANCE_REQUIRED')
    need(type(c['sample_rate']) is int and 8000 <= c['sample_rate'] <= 192000 and type(c['channels']) is int and 1 <= c['channels'] <= 2, 'COMPOSITION_AUDIO_FORMAT')
    need(isinstance(c['parents'], list) and 1 <= len(c['parents']) <= 8 and isinstance(c['pieces'], list) and 1 <= len(c['pieces']) <= 32, 'COMPOSITION_BOUNDS')
    need(not (home / 'IMPORTED.json').exists(), 'CANNOT_REPLACE_ORIGINAL_IMPORT')
    if (home / 'DERIVED.json').exists():
        old = sealed(home / 'DERIVED.json')
        need(old['composition_ref']['sha256'] == composition_sha, 'IDEMPOTENCY_CONFLICT')
        verify(home)
        return ref(home / 'DERIVED.json')
    source_audio = pin(c['audio_ref'])
    need(source_audio.suffix.lower() == '.wav', 'LOSSLESS_WAV_REQUIRED')
    parent_data = [parent_state(row, plan) for row in c['parents']]
    for _, _, _, state, _ in parent_data:
        need(state['media_checks']['original_sample_rate'] == c['sample_rate'] and state['media_checks']['original_channels'] == c['channels'], 'NO_RESAMPLING_OR_CHANNEL_REMAP')
    need(c['models_differ'] is (len({r['model_name'] for r in c['parents']}) > 1), 'MODEL_DIFFERENCE_DISCLOSURE')
    script = (home / plan['script_ref']['path']).read_text('utf-8')
    cursor = 0
    for piece in c['pieces']:
        a, b = piece['script_range']
        need(type(a) is int and type(b) is int and a == cursor and a < b <= len(script), 'COMPOSITION_SCRIPT_RANGE')
        cursor = b
    need(cursor == len(script), 'COMPOSITION_SCRIPT_COVERAGE')
    with claim(home, 'derive'):
        with tempfile.TemporaryDirectory(prefix='pcm-check-', dir=home) as temp:
            temp = Path(temp)
            parent_pcm = []
            for i, (_, _, _, state, _) in enumerate(parent_data):
                floor(home)
                target = temp / f'parent-{i}.raw'
                raw_decode(pin(state['audio_ref']), target, c['sample_rate'], c['channels'])
                parent_pcm.append(target)
            target = temp / 'output.raw'
            frames = raw_decode(source_audio, target, c['sample_rate'], c['channels'])
            need(type(c['frames']) is int and compare_pieces(parent_pcm, target, c['pieces'], c['channels']) == frames == c['frames'], 'COMPOSITION_FRAME_COUNT')
            raw_hashes = [digest(p) for p in parent_pcm]
            output_pcm_sha = digest(target)
        # Store complete raw-parent import evidence as portable bundles.
        (home / 'parents').mkdir(mode=0o700)
        parent_refs = []
        for i, (imp, p, d, state, proofs) in enumerate(parent_data):
            parent_refs.append(dict(import_ref=archive_parent(imp, p, d, home / 'parents' / str(i)), original_import_ref=ref(imp), original_download_ref=state['original_download_ref'], model_name=c['parents'][i]['model_name'], decoded_native_pcm_sha256=raw_hashes[i], model_evidence_sha256=[r['sha256'] for r in proofs]))
        copied = copy_pin(c['audio_ref'], home / 'audio.wav', MAX_MEDIA)
        copied_composition = copy_pin(ref(composition_path), home / 'COMPOSITION.json', MAX_JSON)
        qc = decode(home / 'audio.wav')
        need(qc['codec'] == 'pcm_f32le' and qc['original_sample_rate'] == c['sample_rate'] and qc['original_channels'] == c['channels'] and abs(qc['duration_seconds'] - frames / c['sample_rate']) < .001, 'DERIVED_OUTPUT_FORMAT')
        for r in c['parents']:
            pin(r['import_ref'], cap=MAX_JSON)
        pin(c['audio_ref'])
        return put(home / 'DERIVED.json', dict(schema=SCHEMA, stage='DERIVED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW', created_at=now(), provenance_kind='DERIVED_EXACT_PCM', original_web_download_claimed=False, plan_ref=ref(pp, home), audio_ref=copied, composition_ref=copied_composition, parents=parent_refs, media_checks=qc, exact_pcm_replay_verified=True, output_pcm_sha256=output_pcm_sha, frames=frames, sample_rate=c['sample_rate'], channels=c['channels'], content_approved=False, render_ready=False, publication_ready=False, composition_source_ranges_require_independent_review=True, models_differ=c['models_differ'], code_ref=ref(Path(__file__).absolute())))


def verify_derived(home, plan):
    d = sealed(home / 'DERIVED.json')
    need(d['schema'] == SCHEMA and d['stage'] == 'DERIVED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW' and d['plan_ref'] == ref(home / 'PLAN.json', home), 'DERIVED_PLAN_CHAIN')
    need(d['provenance_kind'] == 'DERIVED_EXACT_PCM' and d['original_web_download_claimed'] is False and d['exact_pcm_replay_verified'] is True, 'DERIVED_NOT_ORIGINAL')
    c = read_json(pin(d['composition_ref'], home, MAX_JSON))
    need(c['source_script_ref']['sha256'] == plan['script_ref']['sha256'] and c['audio_ref']['sha256'] == d['audio_ref']['sha256'] and c['frames'] == d['frames'], 'DERIVED_COMPOSITION_BINDING')
    need(len(d['parents']) == len(c['parents']) and len(d['parents']) > 0, 'DERIVED_PARENT_COUNT')
    provenance = []
    for row, original in zip(d['parents'], c['parents']):
        imp = pin(row['import_ref'], home, MAX_JSON)
        need(row['original_import_ref'] == original['import_ref'] and row['import_ref']['sha256'] == original['import_ref']['sha256'] and row['model_name'] == original['model_name'], 'DERIVED_PARENT_BINDING')
        state = verify(imp.parent)
        p = sealed(imp.parent / 'PLAN.json')
        need(identity(p) == identity(plan) and p['source_ref']['sha256'] == plan['source_ref']['sha256'], 'DERIVED_PARENT_IDENTITY')
        for key in ['voice_id', 'voice_name', 'gender', 'language', 'provider', 'route']:
            need(p[key] == plan[key], 'DERIVED_PARENT_VOICE')
        need(state['original_download_ref'] == row['original_download_ref'], 'DERIVED_DOWNLOAD_BINDING')
        imported = sealed(imp)
        matched = []
        for er in imported['web_evidence_refs']:
            ep = pin(er, imp.parent, 32 * 1024**2)
            if er['sha256'] in row['model_evidence_sha256']:
                e = read_json(ep)
                need(e.get('model') == row['model_name'] and e.get('download', {}).get('sha256') == state['audio_ref']['sha256'], 'DERIVED_MODEL_BINDING')
                matched.append(er['sha256'])
        need(sorted(matched) == sorted(row['model_evidence_sha256']) and matched, 'DERIVED_MODEL_EVIDENCE')
        provenance.append(dict(model_name=row['model_name'], original_download_ref=row['original_download_ref'], parent_import_ref=ref(imp), web_observation_ref=state['web_observation_ref']))
    audio = pin(d['audio_ref'], home)
    need(d['media_checks']['full_decode_verified'] is True and d['content_approved'] is False and d['render_ready'] is False and d['publication_ready'] is False, 'DERIVED_CANNOT_SELF_APPROVE')
    result = dict(stage=d['stage'], provenance_kind='DERIVED_EXACT_PCM', original_web_download_claimed=False, audio_ref=ref(audio), import_ref=ref(home / 'DERIVED.json'), derived_provenance_ref=ref(home / d['composition_ref']['path']), parent_downloads=provenance, media_checks=d['media_checks'], duration_seconds=d['media_checks']['duration_seconds'])
    return d, result


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    for key in ['plan', 'plan-sha256', 'composition', 'composition-sha256']:
        p.add_argument('--' + key, required=True)
    a = p.parse_args()
    try:
        print(json.dumps(ingest_derived(a.plan, a.plan_sha256, a.composition, a.composition_sha256)))
    except (IntakeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as e:
        print(json.dumps({'error': type(e).__name__, 'code': str(e) if isinstance(e, IntakeError) else 'COMPOSITION_FAILED'}))
        raise SystemExit(2)

if __name__ == '__main__':
    main()
