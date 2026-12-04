"""Synthetic local transport/predicate tests; no web/provider operations."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import intake as m
import review as rv

class IntakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp()).resolve()
        cls.audio = cls.shared / 'test.wav'
        subprocess.run([m.tool('ffmpeg'), '-v', 'error', '-nostdin', '-n', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=12', '-c:a', 'pcm_s16le', str(cls.audio)], check=True)
        cls.qc = m.decode(cls.audio)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.shared)

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.home = self.root / 'attempt'
        self.script = self.root / 'script.txt'
        self.script.write_text('Hello.\n\nPhoto credit.\nNo endorsement.')
        self.source = self.root / 'source.txt'
        self.source.write_text('Original approved test source.')
        self.approval = self.js('approval.json', {'fixture': True})
        self.ev = self.js('evidence.json', {'synthetic_test_only': True})
        self.request = dict(schema='sapp0-narration-request-v1', series='gen333', work_id='056', seq=56, use='original', language='en', gender='female', voice_id='testVoiceId', voice_name='Test fixture', script_ref=m.ref(self.script), source_ref=m.ref(self.source), script_approval_ref=m.ref(self.approval))
        self.rp = self.js('request.json', self.request)
        self.planref = m.prepare(self.rp, self.home)
        self.plan = m.read_json(self.home / 'PLAN.json')
        self.web = dict(schema='sapp0-elevenlabs-web-observation-v1', provider='elevenlabs', route='chrome_ui', observed_at='2026-12-03T10:00:00Z', observer='synthetic fixture only', page_url='https://elevenlabs.io/app/speech-synthesis/text-to-speech', script_sha256=m.digest(self.script), voice_id='testVoiceId', voice_name='Test fixture', language='en', gender='female', plan_name='Creator', available_characters=131000, usage_unit='credits', generation_completed=True, download_clicked=True, downloaded_file_sha256=m.digest(self.audio), evidence_refs=[m.ref(self.ev)])
        self.web['language_override'] = dict(status='SELECTED', language='en', evidence_refs=[m.ref(self.ev)])
        self.wp = self.js('web.json', self.web)

    def tearDown(self):
        shutil.rmtree(self.root)

    def js(self, name, data):
        p = self.root / name
        with p.open('x') as f:
            json.dump(data, f)
        return p

    def imported(self):
        with patch.object(m, 'decode', return_value=self.qc):
            return m.ingest(self.home / 'PLAN.json', self.planref['sha256'], self.audio, m.digest(self.audio), self.wp, m.digest(self.wp))

    def played(self):
        imp = self.imported()
        self.pb = self.js('playback.json', dict(schema='sapp0-actual-playback-observation-v1', audio_sha256=m.digest(self.audio), observer='synthetic fixture only', observed_at='2026-12-03T10:05:00Z', player='fixture', played_intervals_seconds=[[0, 1]], audible_audio_observed=True, observation_method='DIRECT_LISTENING', output_signal_observed=True, evidence_refs=[m.ref(self.ev)]))
        self.pbref = m.playback(imp['path'], imp['sha256'], self.pb, m.digest(self.pb))
        return self.pbref

    def review_input(self):
        self.played()
        image = self.root / 'image.ppm'
        image.write_bytes(b'P6\n2 2\n255\n' + b'\x20\x40\x80' * 4)
        display = self.script.read_text()
        spec = self.js('assets.json', dict(schema='sapp0-reviewed-render-assets-v1', source_sha256=m.digest(self.source), title='Test', title_english='Test', credit_line='Photo credit.', no_endorsement_line='No endorsement.', image_ref=m.ref(image), image_approval_ref=m.ref(self.approval), credit_display_range=[8, len(display)]))
        cap = self.js('captions.json', dict(schema='sapp0-reviewed-caption-alignment-v1', audio_sha256=m.digest(self.audio), script_sha256=m.digest(self.script), display_sha256=m.digest(self.script), timing_basis='MEASURED_PLAYBACK_WITH_INDEPENDENT_REVIEW', evidence_refs=[m.ref(self.ev)], cues=[dict(start=0, end=2, script_range=[0, 6], display_range=[0, 6]), dict(start=4, end=11, script_range=[8, len(display)], display_range=[8, len(display)])]))
        r = dict(schema='sapp0-independent-narration-review-v1', series='gen333', work_id='056', seq=56, use='original', reviewer='synthetic independent fixture', reviewed_at='2026-12-03T10:06:00Z', decision='ACCEPT_SOURCE_BOUND_NARRATION', provider='elevenlabs', route='chrome_ui', plan_sha256=self.planref['sha256'], source_sha256=m.digest(self.source), script_sha256=m.digest(self.script), audio_sha256=m.digest(self.audio), playback_sha256=self.pbref['sha256'], source_correspondence_complete=True, voice_selection_verified=True, all_script_sections_verified=True, qualifications=[], evidence_refs=[m.ref(self.ev)], caption_ref=m.ref(cap), display_ref=m.ref(self.script), render_spec_ref=m.ref(spec), caption_text_and_timing_verified=True, render_assets_verified=True)
        return self.js('review.json', r), r

    def test_full_decoder(self):
        self.assertTrue(self.qc['full_decode_verified'])
        self.assertGreater(self.qc['analysis_nonzero_frames'], 0)
        self.assertFalse(self.qc['source_correspondence_verified'])

    def test_prepare_idempotent_conflict(self):
        self.assertEqual(self.planref, m.prepare(self.rp, self.home))
        changed = dict(self.request, gender='male')
        with self.assertRaisesRegex(m.IntakeError, 'IDEMPOTENCY_CONFLICT'):
            m.prepare(self.js('changed.json', changed), self.home)

    def test_nonseries_identity(self):
        r = dict(self.request, series='catch-the-sky', work_id='capsule-123')
        del r['seq']
        out = self.root / 'nonseries'
        m.prepare(self.js('nonseries.json', r), out)
        self.assertEqual('capsule-123', m.verify(out)['work_id'])
        r['seq'] = 123
        with self.assertRaisesRegex(m.IntakeError, 'NON_SERIES_SEQUENCE'):
            m.prepare(self.js('collision.json', r), self.root / 'collision')

    def test_changed_source_ref_rejected(self):
        self.script.write_text('Different')
        with self.assertRaisesRegex(m.IntakeError, 'REF_MISMATCH'):
            m.prepare(self.rp, self.root / 'other')

    def test_web_voice_and_secret_rejected(self):
        for update in ({'voice_id': 'Other'}, {'password': 'forbidden'}, {'page_url': 'https://elevenlabs.io/app?token=forbidden'}):
            with self.assertRaises(m.IntakeError):
                m.web_receipt(dict(self.web, **update), self.plan, m.digest(self.audio))

    def test_quota_observation_required_no_account_fingerprint(self):
        m.web_receipt(self.web, self.plan, m.digest(self.audio))
        with self.assertRaisesRegex(m.IntakeError, 'OBSERVED_QUOTA_REQUIRED'):
            m.web_receipt(dict(self.web, available_characters=None), self.plan, m.digest(self.audio))

    def test_language_override_selection_conflict_and_evidence(self):
        override = dict(status='SELECTED', language='en', evidence_refs=[m.ref(self.ev)])
        m.web_receipt(dict(self.web, language_override=override), self.plan, m.digest(self.audio))
        for changed in (dict(override, language='fr'), dict(override, evidence_refs=[]), dict(override, evidence_refs=[dict(m.ref(self.ev), sha256='0' * 64)])):
            with self.assertRaises(m.IntakeError):
                m.web_receipt(dict(self.web, language_override=changed), self.plan, m.digest(self.audio))

    def test_unavailable_override_requires_recognized_language(self):
        override = dict(status='UNAVAILABLE', language=None, evidence_refs=[m.ref(self.ev)], actual_language='en', actual_language_evidence_refs=[m.ref(self.ev)])
        m.web_receipt(dict(self.web, language_override=override), self.plan, m.digest(self.audio))
        for changed in (dict(override, language='en'), dict(override, actual_language='fr'), dict(override, actual_language_evidence_refs=[]), {k: v for k, v in override.items() if not k.startswith('actual_')}):
            with self.assertRaises(m.IntakeError):
                m.web_receipt(dict(self.web, language_override=changed), self.plan, m.digest(self.audio))

    def test_missing_historical_override_is_not_invented(self):
        # Reproduce the actual pre-contract shape in this temporary fixture only.
        self.plan.pop('web_language_selection_required')
        p = self.home / 'PLAN.json'
        p.write_text(json.dumps(self.plan))
        Path(str(p) + '.sha256').write_text(m.digest(p) + '  PLAN.json\n')
        self.planref = m.ref(p)
        self.web.pop('language_override')
        self.wp.write_text(json.dumps(self.web))
        self.imported()
        state = m.verify(self.home)
        self.assertEqual('HISTORICALLY_UNRECORDED', state['language_override_status'])
        self.assertIsNone(state['observed_language_override'])

    def test_new_plan_requires_selection_or_recognized_auto(self):
        self.assertIs(self.plan['web_language_selection_required'], True)
        missing = {k: v for k, v in self.web.items() if k != 'language_override'}
        with self.assertRaisesRegex(m.IntakeError, 'LANGUAGE_SELECTION_EVIDENCE_REQUIRED_BY_PLAN'):
            m.web_receipt(missing, self.plan, m.digest(self.audio))
        auto = dict(status='AUTO', language=None, evidence_refs=[m.ref(self.ev)], actual_language='en', actual_language_evidence_refs=[m.ref(self.ev)])
        m.web_receipt(dict(self.web, language_override=auto), self.plan, m.digest(self.audio))
        with self.assertRaisesRegex(m.IntakeError, 'RECOGNIZED_LANGUAGE_CONFLICT'):
            m.web_receipt(dict(self.web, language_override=dict(auto, actual_language='fr')), self.plan, m.digest(self.audio))

    def test_import_not_approval_and_idempotence(self):
        first = self.imported()
        self.assertEqual(first, self.imported())
        result = m.verify(self.home)
        self.assertFalse(result['render_ready'])
        self.assertFalse(result['content_approved'])
        self.assertEqual(result['original_download_ref']['sha256'], result['audio_ref']['sha256'])

    def test_media_tamper_rejected(self):
        self.imported()
        with (self.home / 'audio.wav').open('ab') as f:
            f.write(b'changed')
        with self.assertRaisesRegex(m.IntakeError, 'REF_MISMATCH'):
            m.verify(self.home)

    def test_actual_playback_cannot_approve(self):
        first = self.played()
        self.assertEqual(first, m.playback(self.home / 'IMPORTED.json', m.digest(self.home / 'IMPORTED.json'), self.pb, m.digest(self.pb)))
        result = m.verify(self.home)
        self.assertTrue(result['playback_observed'])
        self.assertFalse(result['render_ready'])

    def test_playback_audio_and_ranges(self):
        self.played()
        o = m.read_json(self.pb)
        imp = m.read_json(self.home / 'IMPORTED.json')
        for update in ({'audio_sha256': '0' * 64}, {'played_intervals_seconds': [[0, 30]]}, {'played_intervals_seconds': [[0, 1], [.5, 2]]}, {'audible_audio_observed': False}):
            with self.assertRaises(m.IntakeError):
                m.validate_playback(dict(o, **update), imp)

    def test_instrumented_playback_does_not_claim_hearing(self):
        self.played()
        o = m.read_json(self.pb)
        o.update(observation_method='INSTRUMENTED_OUTPUT_WITH_ASR', audible_audio_observed=False)
        m.validate_playback(o, m.read_json(self.home / 'IMPORTED.json'))
        with self.assertRaisesRegex(m.IntakeError, 'NO_INFERRED_LISTENING'):
            m.validate_playback(dict(o, audible_audio_observed=True), m.read_json(self.home / 'IMPORTED.json'))

    def test_full_acceptance_and_portable_archive(self):
        rp, r = self.review_input()
        accepted = rv.accept(self.home, rp, m.digest(rp))
        self.assertEqual(accepted, rv.accept(self.home, rp, m.digest(rp)))
        self.assertTrue(m.verify(self.home)['render_ready'])
        self.ev.unlink()
        self.script.unlink()
        self.source.unlink()
        moved = self.root / 'moved'
        shutil.copytree(self.home, moved)
        self.assertTrue(m.verify(moved)['render_ready'])
        self.assertEqual(m.verify(moved)['audio_ref']['sha256'], m.digest(self.audio))

    def test_wrong_review_binding_rejected(self):
        rp, r = self.review_input()
        r['audio_sha256'] = '0' * 64
        wrong = self.js('wrong.json', r)
        with self.assertRaisesRegex(m.IntakeError, 'REVIEW_BINDING'):
            rv.accept(self.home, wrong, m.digest(wrong))

    def test_bad_caption_ranges_and_timing(self):
        _, r = self.review_input()
        state = m.verify(self.home)
        files = rv.load_files(r, self.home, self.plan)
        for mode in ('coverage', 'time', 'credit'):
            f = copy.deepcopy(files)
            if mode == 'coverage':
                f['caption']['cues'][1]['script_range'][0] = 9
            elif mode == 'time':
                f['caption']['cues'][1]['start'] = 1
            else:
                f['render_spec']['credit_line'] = 'Changed'
            with self.assertRaises(m.IntakeError):
                rv.validate(r, self.plan, state, f)

    def test_timing_evidence_missing_or_changed_rejected(self):
        _, r = self.review_input()
        state = m.verify(self.home)
        files = rv.load_files(r, self.home, self.plan)
        for refs in ([], [dict(m.ref(self.ev), sha256='0' * 64)]):
            changed = copy.deepcopy(files)
            changed['caption']['evidence_refs'] = refs
            with self.assertRaisesRegex(m.IntakeError, 'TIMING_EVIDENCE_NOT_IN_REVIEW'):
                rv.validate(r, self.plan, state, changed)

    def test_accept_without_playback_rejected(self):
        self.imported()
        with self.assertRaisesRegex(m.IntakeError, 'ACTUAL_PLAYBACK_REQUIRED'):
            rv.accept(self.home, self.ev, m.digest(self.ev))

    def test_symlink_and_sidecar_tamper(self):
        link = self.root / 'link'
        link.symlink_to(self.source)
        with self.assertRaisesRegex(m.IntakeError, 'SYMLINK_FORBIDDEN'):
            m.ref(link)
        (self.home / 'PLAN.json.sha256').write_text('0' * 64 + '  PLAN.json\n')
        with self.assertRaisesRegex(m.IntakeError, 'SIDECAR_MISMATCH'):
            m.verify(self.home)

if __name__ == '__main__':
    unittest.main()
