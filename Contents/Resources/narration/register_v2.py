"""Create-only GEN333 delivery after independent provider-native media review.
Single canonical writer; no generation, publishing, or mutation of older rows.
"""
from pathlib import Path
import argparse
import csv
import io
import json
import os
import re
from intake import (need, pin, ref, digest, read_json, sealed, put, sidecar, copy_pin,
                    verify, floor, now, IntakeError, MAX_JSON, MAX_MEDIA)


def latest(folder):
    rows = [(int(p.name[7:-4]), p) for p in folder.glob('INDEX.v*.tsv') if re.fullmatch(r'INDEX\.v\d+\.tsv', p.name)]
    need(rows, 'CANONICAL_INDEX_MISSING')
    return max(rows)


def index(path):
    side = Path(str(path) + '.sha256')
    need(side.is_file() and side.read_text() == digest(path) + '  ' + path.name + '\n', 'CANONICAL_INDEX_SIDECAR')
    with path.open(encoding='utf-8', newline='') as f:
        r = csv.DictReader(f, delimiter='\t')
        rows = list(r)
        need(len({int(x['seq']) for x in rows}) == len(rows), 'DUPLICATE_CANONICAL_SEQUENCE')
        return r.fieldnames, rows


def encoded_review(r, media_ref, media, render_root):
    need(r.get('schema') == 'sapp0-independent-encoded-media-review-v1' and r.get('decision') == 'CHECKED_NO_FINDINGS', 'INDEPENDENT_ENCODED_REVIEW_REQUIRED')
    need(r.get('media_receipt_ref') == media_ref and r.get('video_ref', {}).get('sha256') == media['video_ref']['sha256'] and r.get('video_ref', {}).get('bytes') == media['video_ref']['bytes'], 'ENCODED_REVIEW_BINDING')
    need(all(r.get(k) == media.get(k) for k in ('series', 'seq', 'work_id', 'use', 'provider', 'route')), 'ENCODED_REVIEW_IDENTITY')
    pin(r['video_ref'])
    for k in ['full_decode_verified', 'caption_contents_and_times_verified', 'actual_encoded_frames_reviewed']:
        need(r.get(k) is True, 'ENCODED_REVIEW_INCOMPLETE')
    need(isinstance(r.get('caption_refs'), list) and sorted((x['sha256'], x['bytes']) for x in r['caption_refs']) == sorted((x['sha256'], x['bytes']) for x in media['captions']), 'ENCODED_CAPTION_REVIEW_BINDING')
    for x in r['caption_refs']:
        pin(x)
    need(isinstance(r.get('evidence_refs'), list) and r['evidence_refs'], 'ENCODED_REVIEW_EVIDENCE')
    for x in r['evidence_refs']:
        pin(x, cap=32 * 1024**2)
    # The copied media files must still equal the independently reviewed outputs.
    pin(media['video_ref'], render_root)
    for x in media['captions']:
        pin(x, render_root)


def tsv(fields, rows):
    f = io.StringIO(newline='')
    w = csv.DictWriter(f, fieldnames=fields, delimiter='\t', lineterminator='\n')
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: int(r['seq'])))
    return f.getvalue()


def canonical_source(stored, sequence, canonical):
    """Resolve a portable source copy by exact canonical sequence and bytes."""
    pin(stored, cap=MAX_JSON)
    expected = re.compile(rf'{sequence:03d}_[a-z0-9-]+\.v[0-9]+\.md')
    candidate = Path(stored['path'])
    if candidate.parent == canonical / 'ESSAYS' and expected.fullmatch(candidate.name):
        return stored
    candidates = [p for p in (canonical / 'ESSAYS').glob(f'{sequence:03d}_*.v*.md') if expected.fullmatch(p.name)]
    need(len(candidates) <= 100, 'SOURCE_REVISION_BOUNDS')
    matches = [ref(p) for p in candidates if p.stat().st_size == stored['bytes'] and digest(p) == stored['sha256']]
    need(len(matches) == 1, 'EXACT_CANONICAL_SOURCE_NOT_UNIQUE')
    return matches[0]


def register(attempt, render_receipt, render_sha, review_path, review_sha, canonical, originals):
    home, g, o = Path(attempt).absolute(), Path(canonical).absolute(), Path(originals).absolute()
    need(all(p.is_dir() and not any(x.is_symlink() for x in (p, *p.parents)) for p in (g, o, g / 'AUDIO', g / 'VIDEOS', g / 'ESSAYS')), 'CANONICAL_DIRECTORY')
    state = verify(home)
    need(state['series'] == 'gen333' and state['use'] == 'original' and state['render_ready'] is True, 'ORIGINAL_READY_REQUIRED')
    seq = state['seq']
    mp = Path(render_receipt).absolute()
    need(digest(mp) == render_sha, 'RENDER_RECEIPT_PIN')
    media = sealed(mp)
    need(media['schema'] == 'sapp0-elevenlabs-render-receipt-v1' and media['stage'] == 'ENCODED_AWAITING_INDEPENDENT_MEDIA_REVIEW' and media['seq'] == seq and media['acceptance_ref'] == state['acceptance_ref'], 'RENDER_ACCEPTANCE_CHAIN')
    need(media['full_decode_verified'] is True and media['source_audio_ref']['sha256'] == state['audio_ref']['sha256'], 'RENDER_AUDIO_CHAIN')
    need(digest(review_path) == review_sha, 'ENCODED_REVIEW_PIN')
    review = read_json(review_path)
    encoded_review(review, ref(mp), media, mp.parent)
    plan, accepted = sealed(home / 'PLAN.json'), sealed(home / 'ACCEPTED.json')
    assets = read_json(pin(accepted['files']['render_spec_ref'], home, MAX_JSON))
    input_source_ref = plan['input_refs']['source_ref']
    source_ref = canonical_source(input_source_ref, seq, g)
    source_path = Path(source_ref['path'])
    match = re.fullmatch(rf'{seq:03d}_([a-z0-9-]+)\.v[0-9]+\.md', source_path.name)
    need(match and source_path.parent == g / 'ESSAYS', 'CANONICAL_SOURCE_IDENTITY')
    stem = f'{seq:03d}_{match.group(1)}'
    text = source_path.read_text('utf-8').split('---\n', 2)
    need(len(text) == 3, 'SOURCE_METADATA')
    meta = {}
    for line in text[1].splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            meta[k] = json.loads(v.strip())
    need(int(meta['seq']) == seq and meta['generation_id'] == f'AG-GEN-333.v1-{seq:03d}' and meta['image_sha256'] == assets['image_ref']['sha256'], 'SOURCE_IMAGE_IDENTITY')
    links = sorted(set(re.findall(r'RX-E[0-9]+', json.dumps(meta.get('rhizomes', [])))))
    need(len(links) >= 3, 'SOURCE_RHIZOME_IDS')
    av, ai = latest(g / 'AUDIO')
    vv, vi = latest(g / 'VIDEOS')
    af, ar = index(ai)
    vf, vr = index(vi)
    need({int(x['seq']) for x in ar} == {int(x['seq']) for x in vr} and not any(int(x['seq']) == seq for x in ar + vr), 'CANONICAL_ALREADY_INDEXED_OR_DIVERGED')
    need(set(af) == set('seq generation_id file language seconds voice sha256 transcript_sha256 narration_receipt'.split()) and set(vf) == set('seq generation_id file language seconds bytes sha256 image_sha256 audio_sha256 srt_files link_ids assembly_receipt'.split()), 'INDEX_SCHEMA_CHANGED')
    prior_completions = [(int(p.stem.split('.v')[-1]), p) for p in o.glob('COMPLETED.v*.json') if re.fullmatch(r'COMPLETED\.v\d+\.json', p.name)]
    need(prior_completions, 'PRIOR_COMPLETION_REQUIRED')
    cv, cp = max(prior_completions)
    old = sealed(cp)
    need(old['delivered_episode_count'] == len(vr) and seq not in old['cumulative_new_sequences'], 'PRIOR_COMPLETION_COUNT')
    previous = {'AUDIO': ref(ai), 'VIDEOS': ref(vi)}
    version = max(av, vv) + 1
    folder = o / f'provider-{seq:03d}-delivery.v1'
    need(not folder.exists(), 'CREATE_ONCE_DELIVERY')
    floor(o)
    need(o.stat().st_dev == g.stat().st_dev, 'ATOMIC_DELIVERY_REQUIRES_SAME_VOLUME')
    lock = o / '.provider-canonical-writer.lock'
    # No blind stale-lock removal: a failed delivery is explicitly incomplete.
    with lock.open('x') as f:
        f.write(json.dumps({'pid': os.getpid(), 'seq': seq, 'created_at': now()}))
    folder.mkdir(mode=0o700)
    (folder / 'staged').mkdir(mode=0o700)
    completed = False
    try:
        audio_ext = Path(state['audio_ref']['path']).suffix.lower()
        sources = [(state['audio_ref'], g / 'AUDIO' / (stem + audio_ext)), (ref(pin(media['video_ref'], mp.parent)), g / 'VIDEOS' / (stem + '.mp4'))]
        for c in media['captions']:
            sources.append((ref(pin(c, mp.parent)), g / 'VIDEOS' / (stem + '.' + Path(c['path']).name)))
        sources.extend([(state['acceptance_ref'], g / 'AUDIO' / (stem + '.PROVIDER_ACCEPTANCE.v1.json')), (state['import_ref'], g / 'AUDIO' / (stem + '.PROVIDER_PROVENANCE.v1.json')), (ref(review_path), g / 'VIDEOS' / (stem + '.INDEPENDENT_MEDIA_REVIEW.v1.json')), (ref(mp), g / 'VIDEOS' / (stem + '.SOURCE_RENDER_RECEIPT.v1.json'))])
        narration_path = g / 'AUDIO' / (stem + '.NARRATION.verification.v1.json')
        assembly_path = g / 'VIDEOS' / (stem + '.ASSEMBLY_RECEIPT.v1.json')
        transport_path = g / 'VIDEOS' / (stem + '.TRANSPORT.v1.json')
        new_indexes = {'AUDIO': g / 'AUDIO' / f'INDEX.v{version}.tsv', 'VIDEOS': g / 'VIDEOS' / f'INDEX.v{version}.tsv'}
        destinations = [dst for _, dst in sources] + [narration_path, assembly_path, transport_path, *new_indexes.values(), o / f'COMPLETED.v{cv+1}.json']
        need(len(destinations) == len(set(destinations)), 'DUPLICATE_DESTINATION')
        need(not any(p.exists() or Path(str(p) + '.sha256').exists() for p in destinations), 'DESTINATION_EXISTS')
        delivered = []
        def expose(source, destination):
            staged = folder / 'staged' / (destination.parent.name + '-' + destination.name)
            copy_pin(source, staged, MAX_MEDIA)
            sidecar(staged)
            # A sidecar filename must describe the canonical leaf, not the staging name.
            side = folder / 'staged' / (destination.parent.name + '-' + destination.name + '.canonical.sha256')
            with side.open('x') as f:
                f.write(digest(staged) + '  ' + destination.name + '\n')
            os.link(staged, destination)
            os.link(side, Path(str(destination) + '.sha256'))
            delivered.append(dict(source=source, destination=ref(destination), bytes_identical=True))
            return ref(destination)
        for src, dst in sources:
            expose(src, dst)
        voice = 'ElevenLabs / ' + state['voice_name']
        narration = dict(schema='sapp0-provider-narration-verification-v1', seq=seq, provider='elevenlabs', route='chrome_ui', voice_id=state['voice_id'], voice_name=state['voice_name'], gender=state['gender'], language=state['language'], provenance_kind=state.get('provenance_kind', 'ORIGINAL_WEB_DOWNLOAD'), audio_ref=ref(sources[0][1]), original_download_ref=state.get('original_download_ref'), parent_downloads=state.get('parent_downloads', []), source_ref=source_ref, script_ref=ref(home / plan['script_ref']['path']), acceptance_ref=state['acceptance_ref'], content_review_ref=state['content_review_ref'], playback_ref=state['playback_ref'], qualifications=state['qualifications'], source_correspondence_from_independent_review=True, direct_listening_claimed=state['human_or_model_listening_claimed'], publication_performed=False)
        nstage = folder / 'NARRATION.json'
        narration['input_source_ref'] = input_source_ref
        narration['canonical_source_same_bytes_verified'] = source_ref['sha256'] == input_source_ref['sha256'] and source_ref['bytes'] == input_source_ref['bytes']
        put(nstage, narration)
        expose(ref(nstage), narration_path)
        assembly = dict(schema='sapp0-provider-media-assembly-delivery-v1', seq=seq, provider='elevenlabs', provenance_kind=narration['provenance_kind'], source_media_receipt_ref=ref(mp), video_ref=ref(sources[1][1]), source_inputs=dict(transcript=source_ref, image=assets['image_ref'], audio=ref(sources[0][1]), narration_receipt=ref(narration_path), alignment=ref(home / accepted['files']['caption_ref']['path'])), independent_media_review_ref=ref(review_path), captions=[row['destination'] for row in delivered if row['destination']['path'].endswith('.srt')], full_decode_verified=True, publication_performed=False)
        astage = folder / 'ASSEMBLY.json'
        put(astage, assembly)
        expose(ref(astage), assembly_path)
        language = {'en': 'English', 'fr': 'French'}[state['language']]
        audio_row = dict(seq=f'{seq:03d}', generation_id=meta['generation_id'], file=sources[0][1].name, language=language, seconds=f"{state['duration_seconds']:.6f}", voice=voice, sha256=state['audio_ref']['sha256'], transcript_sha256=source_ref['sha256'], narration_receipt=str(narration_path))
        video_row = dict(seq=f'{seq:03d}', generation_id=meta['generation_id'], file=sources[1][1].name, language=language, seconds=str(media['duration_seconds']), bytes=str(media['video_ref']['bytes']), sha256=media['video_ref']['sha256'], image_sha256=assets['image_ref']['sha256'], audio_sha256=state['audio_ref']['sha256'], srt_files=','.join(Path(r['path']).name for r in assembly['captions']), link_ids=','.join(links), assembly_receipt=str(assembly_path))
        need(set(audio_row) == set(af) and set(video_row) == set(vf), 'INDEX_SCHEMA_CHANGED')
        # Recheck old indexes immediately before exposing either successor.
        for row in previous.values():
            pin(row)
        need(latest(g / 'AUDIO') == (av, ai) and latest(g / 'VIDEOS') == (vv, vi), 'CANONICAL_ADVANCED_DURING_DELIVERY')
        for typ, fields, rows, newrow in [('AUDIO', af, ar, audio_row), ('VIDEOS', vf, vr, video_row)]:
            stage = folder / (typ + '-INDEX.tsv')
            with stage.open('x', newline='', encoding='utf-8') as f:
                f.write(tsv(fields, rows + [newrow]))
            expose(ref(stage), new_indexes[typ])
            _, check = index(new_indexes[typ])
            need([x for x in check if int(x['seq']) != seq] == rows, 'PRIOR_ROWS_CHANGED')
        transport = dict(schema='sapp0-provider-media-transport-v1', at=now(), seq=seq, generation_id=meta['generation_id'], provider='elevenlabs', voice_id=state['voice_id'], voice_name=state['voice_name'], provenance_kind=narration['provenance_kind'], independent_episode_review_ref=ref(review_path), source_assembly_receipt_ref=ref(mp), source_inputs=assembly['source_inputs'], delivered_files=delivered, indexes={k: ref(v) for k, v in new_indexes.items()}, previous_indexes=previous, existing_files_preserved=True, no_overwrites=True, human_listening_reviewed=state['human_or_model_listening_claimed'], publication_performed=False, series_complete=False, code_ref=ref(Path(__file__).absolute()))
        tstage = folder / 'TRANSPORT.json'
        put(tstage, transport)
        expose(ref(tstage), transport_path)
        completion = dict(schema='sapp0-original-delivery-completion-v4', at=now(), result='CHECKED_DELIVERED', supersedes_completion_ref=ref(cp), latest_indexes={k: ref(v) for k, v in new_indexes.items()}, delivered_episode_count=len(vr) + 1, new_episodes=[dict(seq=seq, provider='elevenlabs', provenance_kind=narration['provenance_kind'], transport_ref=ref(transport_path), independent_media_review_ref=ref(review_path), video_ref=ref(sources[1][1]))], cumulative_new_sequences=old['cumulative_new_sequences'] + [seq], historical_packets_preserved=True, posting_performed=False, human_listening_claimed=state['human_or_model_listening_claimed'], code_ref=ref(Path(__file__).absolute()))
        result = put(o / f'COMPLETED.v{cv+1}.json', completion)
        need(verify(home) == state, 'ACCEPTANCE_CHANGED_DURING_DELIVERY')
        for row in delivered:
            pin(row['destination'])
            p = Path(row['destination']['path'])
            need(Path(str(p) + '.sha256').read_text() == row['destination']['sha256'] + '  ' + p.name + '\n', 'DELIVERY_SIDECAR_MISMATCH')
        put(folder / 'COMPLETE.json', dict(schema='sapp0-provider-delivery-check-v1', completion_ref=result, transport_ref=ref(transport_path), indexes=completion['latest_indexes'], prior_rows_preserved=True, all_delivered_files_rehashed=True))
        completed = True
        return dict(completion=result, transport=ref(transport_path), indexes=completion['latest_indexes'], count=len(vr) + 1)
    finally:
        if completed:
            lock.unlink()


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    for k in ['attempt', 'render-receipt', 'render-sha256', 'review', 'review-sha256', 'canonical-root', 'originals-root']:
        p.add_argument('--' + k, required=True)
    a = p.parse_args()
    try:
        print(json.dumps(register(a.attempt, a.render_receipt, a.render_sha256, a.review, a.review_sha256, a.canonical_root, a.originals_root)))
    except (IntakeError, OSError, ValueError, KeyError) as e:
        print(json.dumps({'error': type(e).__name__, 'code': str(e) if isinstance(e, IntakeError) else 'DELIVERY_FAILED_RETAINED'}))
        raise SystemExit(2)

if __name__ == '__main__':
    main()
