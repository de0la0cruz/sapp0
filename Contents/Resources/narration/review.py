"""Bind an independent source/caption review; importing audio is never approval."""
from pathlib import Path
import math
import re
from intake import (SCHEMA, MAX_JSON, MAX_SCRIPT, need, keys, label, timestamp, identity,
                    pin, ref, digest, read_json, sealed, put, copy_pin, archive_evidence,
                    evidence, claim, now, load_plan)


def ranges(text, spans, code):
    end = 0
    for pair in spans:
        need(isinstance(pair, list) and len(pair) == 2 and all(type(v) is int for v in pair), code)
        a, b = pair
        need(0 <= end <= a < b <= len(text) and not text[end:a].strip() and text[a:b].strip(), code)
        end = b
    need(not text[end:].strip(), code)


def captions(d, plan, audio, duration, sources):
    keys(d, ['schema', 'audio_sha256', 'script_sha256', 'display_sha256', 'timing_basis', 'evidence_refs', 'cues'], ['english_display_sha256', 'display_language'])
    need(d['schema'] == 'sapp0-reviewed-caption-alignment-v1', 'CAPTION_SCHEMA')
    need(d['audio_sha256'] == audio['sha256'] and d['script_sha256'] == plan['script_ref']['sha256'], 'CAPTION_AUDIO_SCRIPT')
    need(d['display_sha256'] == sources['display_ref']['sha256'], 'CAPTION_DISPLAY_PIN')
    script, display = sources['script'], sources['display']
    english = sources.get('english')
    language = d.get('display_language', plan['language'])
    need(isinstance(language, str) and re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*', language), 'DISPLAY_LANGUAGE')
    need(d['timing_basis'] in ('ASR_WORD_TIMES_WITH_INDEPENDENT_REVIEW', 'FORCED_ALIGNMENT_WITH_INDEPENDENT_REVIEW', 'MEASURED_PLAYBACK_WITH_INDEPENDENT_REVIEW'), 'CAPTION_TIMING_BASIS')
    if plan['language'] == 'fr':
        need(english and d.get('english_display_sha256') == sources['english_display_ref']['sha256'], 'FRENCH_ENGLISH_CAPTIONS_REQUIRED')
    if language != 'en':
        need(english and 'english_display_ref' in sources, 'PARALLEL_ENGLISH_DISPLAY_REQUIRED')
    if english is not None:
        need(english and d.get('english_display_sha256') == sources['english_display_ref']['sha256'], 'ENGLISH_DISPLAY_PIN')
    else:
        need('english_display_sha256' not in d, 'ENGLISH_DISPLAY_FILE_REQUIRED')
    cues = d['cues']
    need(isinstance(cues, list) and 1 <= len(cues) <= 3000, 'CAPTION_COUNT')
    last = 0
    out = []
    for c in cues:
        keys(c, ['start', 'end', 'script_range', 'display_range'], ['english_range'])
        a, b = c['start'], c['end']
        need(all(type(v) in (int, float) and math.isfinite(v) for v in (a, b)) and 0 <= last <= a < b <= duration + .05, 'CAPTION_TIME')
        need(.3 <= b - a <= 20, 'CAPTION_DURATION')
        for key, text in [('script_range', script), ('display_range', display)] + ([('english_range', english)] if english else []):
            pair = c.get(key)
            need(isinstance(pair, list) and len(pair) == 2 and all(type(v) is int for v in pair) and 0 <= pair[0] < pair[1] <= len(text), 'CAPTION_RANGE')
        original = ' '.join(display[slice(*c['display_range'])].split())
        eng = ' '.join(english[slice(*c['english_range'])].split()) if english else original
        need(original and eng and max(len(original), len(eng)) <= 360 and max(len(original), len(eng)) / (b - a) <= 42, 'CAPTION_READABILITY')
        need(not any(ord(x) < 32 for x in original + eng), 'CAPTION_CONTROL')
        out.append(dict(c, original=original, english=eng, bilingual=original if original == eng else original + '\n' + eng))
        last = b
    ranges(script, [c['script_range'] for c in cues], 'SCRIPT_COVERAGE')
    ranges(display, [c['display_range'] for c in cues], 'DISPLAY_COVERAGE')
    if english:
        ranges(english, [c['english_range'] for c in cues], 'ENGLISH_COVERAGE')
    need(cues[0]['start'] <= 5 and duration - cues[-1]['end'] <= 5, 'AUDIO_CAPTION_COVERAGE')
    return out


def validate(review, plan, state, files, archived_evidence=None, home=None):
    required = ['schema', 'series', 'work_id', 'use', 'reviewer', 'reviewed_at', 'decision', 'provider', 'route', 'plan_sha256', 'source_sha256', 'script_sha256', 'audio_sha256', 'playback_sha256', 'source_correspondence_complete', 'voice_selection_verified', 'all_script_sections_verified', 'qualifications', 'evidence_refs']
    optional = ['seq', 'caption_ref', 'display_ref', 'english_display_ref', 'render_spec_ref', 'caption_text_and_timing_verified', 'render_assets_verified', 'display_language']
    keys(review, required, optional)
    need(review['schema'] == 'sapp0-independent-narration-review-v1' and review['decision'] == 'ACCEPT_SOURCE_BOUND_NARRATION', 'INDEPENDENT_REVIEW_REQUIRED')
    need(identity(review) == identity(plan), 'REVIEW_IDENTITY')
    label(review['reviewer'])
    timestamp(review['reviewed_at'])
    need(review['provider'] == 'elevenlabs' and review['route'] == 'chrome_ui', 'REVIEW_PROVIDER')
    for key, expected in [('plan_sha256', state['plan_ref']['sha256']), ('source_sha256', plan['source_ref']['sha256']), ('script_sha256', plan['script_ref']['sha256']), ('audio_sha256', state['audio_ref']['sha256']), ('playback_sha256', state['playback_ref']['sha256'])]:
        need(review[key] == expected, 'REVIEW_BINDING_' + key.upper())
    for key in ['source_correspondence_complete', 'voice_selection_verified', 'all_script_sections_verified']:
        need(review[key] is True, 'SOURCE_REVIEW_INCOMPLETE')
    evidence(review['evidence_refs'], archived_evidence, home)
    script = files['script']
    need(isinstance(review['qualifications'], list) and len(review['qualifications']) <= 1000, 'QUALIFICATION_SCHEMA')
    for q in review['qualifications']:
        keys(q, ['script_range', 'reason', 'evidence_index'])
        label(q['reason'], 1000)
        a, b = q['script_range']
        need(type(a) is int and type(b) is int and 0 <= a < b <= len(script), 'QUALIFICATION_RANGE')
        need(type(q['evidence_index']) is int and 0 <= q['evidence_index'] < len(review['evidence_refs']), 'QUALIFICATION_EVIDENCE')
    ready = 'caption_ref' in review and 'render_spec_ref' in review
    if plan['series'] == 'gen333' and plan['use'] == 'original':
        need(ready, 'ORIGINAL_REQUIRES_CAPTIONS_AND_IMAGE_REVIEW')
    if 'caption_ref' in review:
        need(review.get('caption_text_and_timing_verified') is True and 'display_ref' in review, 'CAPTION_REVIEW_INCOMPLETE')
        need(review.get('display_language', plan['language']) == files['caption'].get('display_language', plan['language']), 'DISPLAY_LANGUAGE_REVIEW_BINDING')
        if 'display_language' in files['caption']:
            need('display_language' in review, 'EXPLICIT_DISPLAY_LANGUAGE_REVIEW_REQUIRED')
        timing_refs = files['caption'].get('evidence_refs')
        need(isinstance(timing_refs, list) and 1 <= len(timing_refs) <= 20 and all(r in review['evidence_refs'] for r in timing_refs), 'TIMING_EVIDENCE_NOT_IN_REVIEW')
        # Reviewer evidence has already been pinned above (or its exact portable copy).
        data = captions(files['caption'], plan, state['audio_ref'], state['duration_seconds'], files)
        # Each accepted uncertain phrase stays inside one measured cue.
        for q in review['qualifications']:
            a, b = q['script_range']
            need(sum(c['script_range'][0] <= a < b <= c['script_range'][1] for c in data) == 1, 'QUALIFIED_PHRASE_SPLIT')
    else:
        data = []
    if 'render_spec_ref' in review:
        need(ready and review.get('render_assets_verified') is True, 'RENDER_ASSETS_UNREVIEWED')
        spec = files['render_spec']
        keys(spec, ['schema', 'source_sha256', 'title', 'title_english', 'credit_line', 'no_endorsement_line', 'image_ref', 'image_approval_ref', 'credit_display_range'])
        need(spec['schema'] == 'sapp0-reviewed-render-assets-v1' and spec['source_sha256'] == plan['source_ref']['sha256'], 'RENDER_SOURCE')
        for k in ['title', 'title_english', 'credit_line', 'no_endorsement_line']:
            label(spec[k], 3000)
        a, b = spec['credit_display_range']
        need(type(a) is int and type(b) is int and 0 <= a < b <= len(files['display']), 'CREDIT_RANGE')
        need(files['display'][a:b] == spec['credit_line'] + '\n' + spec['no_endorsement_line'], 'EXACT_CREDIT_REQUIRED')
        body = [c for c in data if c['display_range'][0] < a]
        need(body and all(c['end'] <= state['duration_seconds'] - 8 for c in body), 'END_CARD_WOULD_HIDE_BODY')
        if files['caption'].get('display_language', plan['language']) != plan['language']:
            # The translated card must start at an actual paired cue boundary.
            need(any(c['display_range'][0] == a for c in data), 'PARALLEL_CREDIT_BOUNDARY_UNMAPPED')
    return ready


def load_files(review, home, plan, copies=None):
    files = {'script': (home / plan['script_ref']['path']).read_text('utf-8')}
    for key in ['display_ref', 'english_display_ref', 'caption_ref', 'render_spec_ref']:
        if key not in review:
            continue
        target = pin(copies[key], home, MAX_JSON) if copies else pin(review[key], cap=MAX_JSON)
        if copies:
            need(copies[key]['sha256'] == review[key]['sha256'] and copies[key]['bytes'] == review[key]['bytes'], 'REVIEW_FILE_COPY')
        name = {'display_ref': 'display', 'english_display_ref': 'english', 'caption_ref': 'caption', 'render_spec_ref': 'render_spec'}[key]
        files[name] = target.read_text('utf-8') if name in ('display', 'english') else read_json(target)
        files[key] = review[key]
    if 'render_spec' in files:
        for key in ['image_ref', 'image_approval_ref']:
            original = files['render_spec'][key]
            target = pin(copies[key], home, 32 * 1024**2) if copies else pin(original, cap=32 * 1024**2)
            if copies:
                need(copies[key]['sha256'] == original['sha256'] and copies[key]['bytes'] == original['bytes'], 'ASSET_COPY_BINDING')
            files[key] = ref(target)
    return files


def accept(attempt, review_path, review_sha):
    from intake import verify
    home = Path(attempt).absolute()
    state = verify(home)
    need(state.get('playback_observed') is True, 'ACTUAL_PLAYBACK_REQUIRED')
    _, p = load_plan(home / 'PLAN.json', state['plan_ref']['sha256'], True)
    need(digest(review_path) == review_sha, 'REVIEW_PIN')
    r = read_json(review_path)
    files = load_files(r, home, p)
    ready = validate(r, p, state, files)
    target = home / 'ACCEPTED.json'
    if target.exists():
        need(sealed(target)['review_ref']['sha256'] == review_sha, 'IDEMPOTENCY_CONFLICT')
        return ref(target)
    with claim(home, 'accept'):
        copies = {}
        for key, name in [('display_ref', 'display.txt'), ('english_display_ref', 'english-display.txt'), ('caption_ref', 'CAPTIONS.json'), ('render_spec_ref', 'RENDER_ASSETS.json')]:
            if key in r:
                copies[key] = copy_pin(r[key], home / name, MAX_JSON)
        if 'render_spec' in files:
            for key, name in [('image_ref', 'portrait' + Path(files['image_ref']['path']).suffix.lower()), ('image_approval_ref', 'IMAGE_APPROVAL.json')]:
                copies[key] = copy_pin(files['render_spec'][key], home / name, 32 * 1024**2)
        er = archive_evidence(r['evidence_refs'], home, 'review-evidence')
        cr = []
        if 'caption' in files:
            cr = archive_evidence(files['caption']['evidence_refs'], home, 'caption-evidence')
        rr = copy_pin(ref(review_path), home / 'CONTENT_REVIEW.json', MAX_JSON)
        return put(target, dict(schema=SCHEMA, stage='READY_FOR_RENDER' if ready else 'ACCEPTED_AUDIO', created_at=now(), plan_ref=ref(home / 'PLAN.json', home), import_ref=ref(home / ('DERIVED.json' if (home / 'DERIVED.json').exists() else 'IMPORTED.json'), home), playback_ref=ref(home / 'PLAYBACK.json', home), review_ref=rr, files=copies, evidence_refs=er, caption_evidence_refs=cr, content_approved=True, render_ready=ready, publication_ready=False, qualifications=r['qualifications'], assessment_basis='INDEPENDENT_REFERENCED_REVIEW_NOT_IMPORTER_INFERENCE'))


def verify_acceptance(home, state):
    a = sealed(home / 'ACCEPTED.json')
    need(a['schema'] == SCHEMA and a['plan_ref'] == ref(home / 'PLAN.json', home) and a['import_ref'] == ref(home / ('DERIVED.json' if (home / 'DERIVED.json').exists() else 'IMPORTED.json'), home) and a['playback_ref'] == ref(home / 'PLAYBACK.json', home), 'ACCEPTANCE_CHAIN')
    p = sealed(home / 'PLAN.json')
    r = read_json(pin(a['review_ref'], home, MAX_JSON))
    files = load_files(r, home, p, a['files'])
    ready = validate(r, p, state, files, a['evidence_refs'], home)
    if 'caption' in files:
        evidence(files['caption']['evidence_refs'], a['caption_evidence_refs'], home)
    need(a['content_approved'] is True and a['render_ready'] is ready and a['publication_ready'] is False and a['qualifications'] == r['qualifications'], 'ACCEPTANCE_FLAGS')
    need(a['stage'] == ('READY_FOR_RENDER' if ready else 'ACCEPTED_AUDIO'), 'ACCEPTANCE_STAGE')
    result = dict(stage=a['stage'], content_approved=True, render_ready=ready, publication_ready=False, acceptance_ref=ref(home / 'ACCEPTED.json'), content_review_ref=ref(home / a['review_ref']['path']), qualifications=r['qualifications'])
    if 'display_language' in r:
        result['display_language'] = r['display_language']
        result['parallel_english_captions'] = r['display_language'] != 'en'
    return result
