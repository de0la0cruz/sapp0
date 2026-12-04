"""Native PCM provenance tests, synthetic sources only."""
import copy
import json
import shutil
import subprocess
import unittest
from pathlib import Path
import intake as m
import compose as c
from test_intake import IntakeTests

class CompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        IntakeTests.setUpClass()

    @classmethod
    def tearDownClass(cls):
        IntakeTests.tearDownClass()

    def setUp(self):
        self.f = IntakeTests()
        self.f.setUp()
        f = self.f
        proof = f.js('model-evidence.json', dict(synthetic=True, model='Fixture v1', download=m.ref(f.audio)))
        f.web['evidence_refs'] = [m.ref(proof)]
        f.web['language_override']['evidence_refs'] = [m.ref(proof)]
        f.wp = f.js('model-web.json', f.web)
        imported = f.imported()
        self.parent = f.home
        self.home = f.root / 'derived'
        self.plan = m.prepare(f.rp, self.home)
        self.audio = f.root / 'derived-audio.wav'
        subprocess.run([m.tool('ffmpeg'), '-nostdin', '-n', '-v', 'error', '-i', str(f.audio), '-c:a', 'pcm_f32le', str(self.audio)], check=True)
        self.spec = dict(schema='sapp0-native-provider-composition-v1', source_script_ref=m.ref(f.script), parents=[dict(import_ref=imported, model_name='Fixture v1', model_observation_ref=m.ref(f.home / 'WEB_OBSERVATION.json'))], pieces=[dict(parent_index=0, parent_frames=[0, 192000], output_frames=[0, 192000], script_range=[0, len(f.script.read_text())])], audio_ref=m.ref(self.audio), sample_rate=16000, channels=1, frames=192000, pcm_encoding='IEEE_FLOAT32_LE', exact_pcm_concatenation=True, no_resampling=True, no_gain_change=True, no_crossfade=True, no_synthetic_silence=True, joins=[], full_source_correspondence_review_pending=True, models_differ=False, same_observed_voice_id='testVoiceId', original_web_download_claimed=False, code_ref=m.ref(Path(__file__).resolve()))

    def tearDown(self):
        self.f.tearDown()

    def run_spec(self, spec=None, name='composition.json'):
        p = self.f.js(name, spec or self.spec)
        return c.ingest_derived(self.home / 'PLAN.json', self.plan['sha256'], p, m.digest(p))

    def test_exact_derived_not_original_and_portable(self):
        rr = self.run_spec()
        state = m.verify(self.home)
        self.assertEqual(state['provenance_kind'], 'DERIVED_EXACT_PCM')
        self.assertNotIn('original_download_ref', state)
        self.assertFalse(state['content_approved'])
        self.assertEqual(state['parent_downloads'][0]['model_name'], 'Fixture v1')
        moved = self.f.root / 'moved-derived'
        shutil.copytree(self.home, moved)
        shutil.rmtree(self.parent)
        self.assertEqual(m.verify(moved)['audio_ref']['sha256'], m.digest(self.audio))

    def test_wrong_native_bytes_rejected(self):
        spec = copy.deepcopy(self.spec)
        spec['pieces'][0]['parent_frames'] = [1, 192000]
        spec['pieces'][0]['output_frames'] = [0, 191999]
        with self.assertRaisesRegex(m.IntakeError, 'COMPOSITION_PCM_MISMATCH'):
            self.run_spec(spec)

    def test_model_mismatch_rejected(self):
        spec = copy.deepcopy(self.spec)
        spec['parents'][0]['model_name'] = 'Invented model'
        with self.assertRaisesRegex(m.IntakeError, 'MODEL_AND_NATIVE_DOWNLOAD'):
            self.run_spec(spec)

    def test_transform_and_invented_frame_rejected(self):
        for i, key in enumerate(['no_resampling', 'no_gain_change', 'no_crossfade', 'no_synthetic_silence']):
            spec = copy.deepcopy(self.spec)
            spec[key] = False
            with self.assertRaisesRegex(m.IntakeError, 'UNSUPPORTED_AUDIO_TRANSFORM'):
                self.run_spec(spec, f'bad-{i}.json')

    def test_different_voice_target_rejected(self):
        request = dict(self.f.request, voice_id='WrongVoice')
        root = self.f.root / 'wrong-voice'
        pr = m.prepare(self.f.js('wrong-request.json', request), root)
        spec = copy.deepcopy(self.spec)
        spec['same_observed_voice_id'] = 'WrongVoice'
        path = self.f.js('wrong-voice-spec.json', spec)
        with self.assertRaisesRegex(m.IntakeError, 'COMPOSITION_VOICE_OR_LANGUAGE'):
            c.ingest_derived(root / 'PLAN.json', pr['sha256'], path, m.digest(path))

    def test_derived_playback_retains_audio_hash(self):
        rr = self.run_spec()
        o = self.f.js('derived-playback.json', dict(schema='sapp0-actual-playback-observation-v1', audio_sha256=m.digest(self.audio), observer='Synthetic only', observed_at='2026-12-03T00:00:00Z', player='fixture', played_intervals_seconds=[[0,1]], audible_audio_observed=False, observation_method='INSTRUMENTED_OUTPUT_WITH_ASR', output_signal_observed=True, evidence_refs=[m.ref(self.f.ev)]))
        m.playback(rr['path'], rr['sha256'], o, m.digest(o))
        state = m.verify(self.home)
        self.assertTrue(state['playback_observed'])
        self.assertFalse(state['human_or_model_listening_claimed'])
        self.assertFalse(state['render_ready'])

if __name__ == '__main__':
    unittest.main()
