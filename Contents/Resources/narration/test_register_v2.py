"""Synthetic transport fixtures only; no provider, audio/content or posting claims."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import intake as m
import register_v2 as r

AF = 'seq generation_id file language seconds voice sha256 transcript_sha256 narration_receipt'.split()
VF = 'seq generation_id file language seconds bytes sha256 image_sha256 audio_sha256 srt_files link_ids assembly_receipt'.split()

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.g, self.o, self.a, self.v = [self.root / p for p in ('canonical', 'originals', 'attempt', 'render')]
        for p in [self.g, self.o, self.a, self.v, *[self.g / n for n in ('AUDIO', 'VIDEOS', 'ESSAYS')]]:
            p.mkdir()
        def raw(p, text):
            p.write_text(text)
            return m.ref(p)
        self.raw = raw
        image = raw(self.a / 'portrait.png', 'fixture image bytes')
        source = self.g / 'ESSAYS/056_test.v2.md'
        meta = {'seq': '056', 'generation_id': 'AG-GEN-333.v1-056', 'image_sha256': image['sha256'], 'rhizomes': ['RX-E000001', 'RX-E000002', 'RX-E000003']}
        source.write_text('---\n' + ''.join(k + ': ' + json.dumps(v) + '\n' for k, v in meta.items()) + '---\nFixture source.')
        script = raw(self.a / 'script.txt', 'Fixture script.')
        audio = raw(self.a / 'audio.wav', 'fixture native PCM bytes')
        self.assets = m.put(self.a / 'assets.json', {'image_ref': image})
        caps = m.put(self.a / 'captions.json', {'fixture': True})
        approval = m.put(self.a / 'content.json', {'fixture': True})
        playback = m.put(self.a / 'PLAYBACK.json', {'fixture': True})
        plan = m.put(self.a / 'PLAN.json', {'input_refs': {'source_ref': m.ref(source)}, 'script_ref': dict(script, path='script.txt')})
        accepted = m.put(self.a / 'ACCEPTED.json', {'files': {'render_spec_ref': dict(self.assets, path='assets.json'), 'caption_ref': dict(caps, path='captions.json')}})
        imported = m.put(self.a / 'DERIVED.json', {'fixture': True})
        self.state = dict(series='gen333', work_id='056', seq=56, use='original', render_ready=True, audio_ref=audio, acceptance_ref=accepted, import_ref=imported, provider='elevenlabs', voice_name='Fixture', voice_id='fixture', language='en', gender='female', provenance_kind='DERIVED_EXACT_PCM', parent_downloads=[], content_review_ref=approval, playback_ref=playback, qualifications=[], human_or_model_listening_claimed=False, duration_seconds=12)
        video = raw(self.v / 'video.mp4', 'fixture encoded bytes')
        subtitle = raw(self.v / 'en.srt', '1\n00:00:00,000 --> 00:00:01,000\nFixture\n')
        self.media = dict(schema='sapp0-elevenlabs-render-receipt-v1', stage='ENCODED_AWAITING_INDEPENDENT_MEDIA_REVIEW', series='gen333', seq=56, work_id='056', use='original', provider='elevenlabs', route='chrome_ui', acceptance_ref=accepted, source_audio_ref=audio, full_decode_verified=True, video_ref=dict(video, path='video.mp4'), captions=[dict(subtitle, path='en.srt')], duration_seconds=12)
        self.mp = self.v / 'MEDIA_RECEIPT.json'
        mr = m.put(self.mp, self.media)
        self.review = dict(schema='sapp0-independent-encoded-media-review-v1', decision='CHECKED_NO_FINDINGS', series='gen333', seq=56, work_id='056', use='original', provider='elevenlabs', route='chrome_ui', media_receipt_ref=mr, video_ref=video, caption_refs=[subtitle], full_decode_verified=True, caption_contents_and_times_verified=True, actual_encoded_frames_reviewed=True, evidence_refs=[approval])
        self.rp = self.root / 'review.json'
        m.put(self.rp, self.review)
        self.priors = {}
        for typ, fields in [('AUDIO', AF), ('VIDEOS', VF)]:
            p = self.g / typ / 'INDEX.v2.tsv'
            old = {k: 'old-' + k for k in fields}
            old['seq'] = '001'
            p.write_text(r.tsv(fields, [old]))
            m.sidecar(p)
            self.priors[typ] = (m.ref(p), old)
        m.put(self.o / 'COMPLETED.v1.json', {'delivered_episode_count': 1, 'cumulative_new_sequences': [1]})
        self.guard = patch.object(r, 'verify', return_value=self.state)
        self.guard.start()

    def tearDown(self):
        self.guard.stop()
        self.tmp.cleanup()

    def run_register(self):
        return r.register(self.a, self.mp, m.digest(self.mp), self.rp, m.digest(self.rp), self.g, self.o)

    def test_transport_preserves_rows_bytes_and_provider(self):
        out = self.run_register()
        self.assertEqual(2, out['count'])
        for typ, (prior, old) in self.priors.items():
            m.pin(prior)
            _, rows = r.index(Path(out['indexes'][typ]['path']))
            self.assertEqual(old, rows[0])
            self.assertEqual('056', rows[1]['seq'])
        transport = m.sealed(Path(out['transport']['path']))
        self.assertFalse(transport['publication_performed'])
        self.assertFalse(transport['human_listening_reviewed'])
        for row in transport['delivered_files']:
            self.assertEqual(row['source']['sha256'], m.ref(row['destination']['path'])['sha256'])
        narration = m.sealed(self.g / 'AUDIO/056_test.NARRATION.verification.v1.json')
        self.assertEqual('DERIVED_EXACT_PCM', narration['provenance_kind'])
        self.assertIsNone(narration['original_download_ref'])
        before = m.digest(self.g / 'VIDEOS/056_test.mp4')
        with self.assertRaisesRegex(m.IntakeError, 'CANONICAL_ALREADY_INDEXED'):
            self.run_register()
        self.assertEqual(before, m.digest(self.g / 'VIDEOS/056_test.mp4'))

    def test_unreviewed_or_mutated_media_cannot_expose_index(self):
        for key in ['full_decode_verified', 'caption_contents_and_times_verified', 'actual_encoded_frames_reviewed']:
            bad = dict(self.review, **{key: False})
            with self.assertRaisesRegex(m.IntakeError, 'ENCODED_REVIEW_INCOMPLETE'):
                r.encoded_review(bad, m.ref(self.mp), self.media, self.v)
        (self.v / 'video.mp4').write_text('tampered')
        with self.assertRaisesRegex(m.IntakeError, 'REF_MISMATCH'):
            self.run_register()
        self.assertFalse((self.g / 'VIDEOS/INDEX.v3.tsv').exists())
        self.assertFalse((self.o / '.provider-canonical-writer.lock').exists())

    def test_existing_destination_cannot_be_clobbered(self):
        p = self.g / 'VIDEOS/056_test.mp4'
        p.write_text('existing unrelated bytes')
        prior = m.ref(p)
        with self.assertRaisesRegex(m.IntakeError, 'DESTINATION_EXISTS'):
            self.run_register()
        m.pin(prior)
        self.assertFalse((self.g / 'VIDEOS/INDEX.v3.tsv').exists())

    def test_wrong_identity_or_caption_review_rejected(self):
        for bad in [dict(self.review, seq=57), dict(self.review, caption_refs=[]), dict(self.review, evidence_refs=[])]:
            with self.assertRaises(m.IntakeError):
                r.encoded_review(bad, m.ref(self.mp), self.media, self.v)

    def test_symlinked_canonical_subdirectory_rejected(self):
        (self.g / 'AUDIO/INDEX.v2.tsv').unlink()
        (self.g / 'AUDIO/INDEX.v2.tsv.sha256').unlink()
        (self.g / 'AUDIO').rmdir()
        (self.g / 'AUDIO').symlink_to(self.v, target_is_directory=True)
        with self.assertRaisesRegex(m.IntakeError, 'CANONICAL_DIRECTORY'):
            self.run_register()

    def test_portable_source_copy_resolves_only_exact_revision(self):
        source = self.g / 'ESSAYS/056_test.v2.md'
        copied = self.root / 'source.txt'
        copied.write_bytes(source.read_bytes())
        self.assertEqual(m.ref(source), r.canonical_source(m.ref(copied), 56, self.g))
        p = self.a / 'PLAN.json'
        plan = m.sealed(p)
        plan['input_refs']['source_ref'] = m.ref(copied)
        p.write_text(json.dumps(plan))
        Path(str(p) + '.sha256').write_text(m.digest(p) + '  PLAN.json\n')
        out = self.run_register()
        transport = m.sealed(Path(out['transport']['path']))
        self.assertEqual(m.ref(source), transport['source_inputs']['transcript'])
        narration = m.sealed(self.g / 'AUDIO/056_test.NARRATION.verification.v1.json')
        self.assertEqual(m.ref(copied), narration['input_source_ref'])
        self.assertTrue(narration['canonical_source_same_bytes_verified'])

    def test_portable_source_mismatch_or_ambiguity_rejected(self):
        source = self.g / 'ESSAYS/056_test.v2.md'
        copied = self.root / 'source.txt'
        copied.write_bytes(source.read_bytes() + b' changed')
        with self.assertRaisesRegex(m.IntakeError, 'EXACT_CANONICAL_SOURCE_NOT_UNIQUE'):
            r.canonical_source(m.ref(copied), 56, self.g)
        copied.write_bytes(source.read_bytes())
        (source.parent / '056_test.v3.md').write_bytes(source.read_bytes())
        with self.assertRaisesRegex(m.IntakeError, 'EXACT_CANONICAL_SOURCE_NOT_UNIQUE'):
            r.canonical_source(m.ref(copied), 56, self.g)

if __name__ == '__main__':
    unittest.main()
