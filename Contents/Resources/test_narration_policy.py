import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import narration_policy as policy


def producer():
    spec = importlib.util.spec_from_file_location('legacy_podcast_producer', Path(__file__).parent/'podcasts/produce.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NarrationPolicyTests(unittest.TestCase):
    def test_legacy_provider_and_wrong_route_are_rejected(self):
        for provider, route in [('piper', 'local'), ('chatgpt', 'chrome_ui'), ('elevenlabs', 'api')]:
            with self.assertRaises(policy.NarrationPolicyError):
                policy.require_generation_provider(provider, route)
        self.assertEqual(policy.require_generation_provider('elevenlabs', 'chrome_ui')['required_plan'], 'Creator')

    def test_missing_and_fallback_policy_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'policy.json'
            with self.assertRaises(policy.NarrationPolicyError): policy.load_policy(path)
            data = policy.load_policy();data['silent_fallback'] = True
            path.write_text(json.dumps(data))
            with self.assertRaises(policy.NarrationPolicyError): policy.load_policy(path)

    def test_existing_verified_receipt_remains_readable_without_piper(self):
        module = producer()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp);audio = dest/'female.mp3';audio.write_bytes(b'preserved historical test fixture')
            old = dict(text_sha256='script', sha256=module.hash_file(audio), model_sha256=module.MODEL_HASH)
            (dest/'female.json').write_text(json.dumps(old))
            with patch.object(module, 'get_voice', side_effect=AssertionError('No synthesis during historical read')):
                self.assertEqual(module.render(1, 'female', {'text_sha256':'script'}, 'old text', dest), old)

    def test_new_production_stops_before_creating_episode_or_script(self):
        module = producer()
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(module, 'EPISODES', Path(tmp)), patch.object(module, 'prepare_script') as script:
                with self.assertRaises(policy.NarrationPolicyError): module.produce({'seq':1})
                script.assert_not_called()
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_new_render_and_voice_load_are_blocked(self):
        module = producer()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(policy.NarrationPolicyError): module.render(1,'female',{},'text',Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])
        with self.assertRaises(policy.NarrationPolicyError): module.get_voice()


if __name__ == '__main__': unittest.main()
