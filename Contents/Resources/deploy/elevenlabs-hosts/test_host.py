"""Local negative and idempotency coverage; never generates speech or uses Chrome."""
import tempfile
import unittest
from pathlib import Path
import json
import os
import subprocess
import sys
import wave
from types import SimpleNamespace
import catch_speech
from unittest.mock import patch
import host_voice as host

class TestExternalRoute(unittest.TestCase):
    def test_canonical_prepare_and_policy(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(host,'QUEUE',Path(temp)/'queue'):
            source=Path(temp)/'source.txt';source.write_text('Temporary local validation fixture.')
            words=[source.read_text()];home=host.enqueue('catch-the-sky',source,words,['en'])
            self.assertEqual(home,host.enqueue('catch-the-sky',source,words,['en']))
            with self.assertRaises(host.NarrationPending):host.approved_audio(home)
            approval=Path(temp)/'test-only.json';approval.write_text('{"usage":"test-only; never generate media"}')
            records=host.prepare(home,'female','testonly','Synthetic test fixture',approval)
            self.assertEqual(records,host.prepare(home,'female','testonly','Synthetic test fixture',approval))
            status=host.command('verify','--attempt',home/records[0]['attempt'])
            self.assertEqual((status['series'],status['stage'],status['render_ready']),('catch-the-sky','PLANNED',False))
            with self.assertRaises(host.NarrationPending):host.approved_audio(home)
            with self.assertRaises(host.NarrationPending):host.enqueue('spark-spanish',source,['Prueba'],['es'])
            with self.assertRaises(ValueError):host.enqueue('gen333',source,words,['en'])
            with self.assertRaises(ValueError):host.immutable(home/'source.txt',b'changed')
            with self.assertRaises(ValueError):host.prepare(home,'female','another','Another test selection',approval)
    def test_catalog_and_preassigned_voice_precedence(self):
        directory = host.load(host.DIRECTORY)
        for row in directory['voices']:
            found=host.catalog_voice(row['language'],row['gender'])
            self.assertEqual((found['voice_id'],found['voice_name']),(row['voice_id'],row['voice_name']))
        with tempfile.TemporaryDirectory() as tmp, patch.object(host,'QUEUE',Path(tmp)/'queue'):
            original=Path(tmp)/'source.txt'
            original.write_text('Texte.')
            home=host.enqueue('weekly-ai-podcast',original,['Texte.'],['fr'],edition='fr-female',use='podcast')
            selected=host.catalog_voice('fr','female')
            self.assertEqual(host.choose_voice(home,'female',None,None,True),(selected['voice_id'],selected['voice_name']))
            special=('private-test-assignment','Named assignment fixture')
            self.assertEqual(host.choose_voice(home,'female',*special,True),special)
            approval=Path(tmp)/'approval.json';approval.write_text('{"fixture":true}')
            host.prepare(home,'female',*special,approval)
            self.assertEqual(host.choose_voice(home,'female',None,None,True),special)
            with self.assertRaises(ValueError):host.choose_voice(home,'male',None,None,True)

    def test_separate_editions_and_exact_utf8(self):
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            script = tmp/'reviewed.txt'
            script.write_bytes('État un.\r\nÉtat deux.\r\n'.encode())
            source = tmp/'source.txt'
            source.write_bytes(b'original')
            env = dict(os.environ, SAPP0_EXTERNAL_NARRATION=str(tmp/'queue'))
            params = [sys.executable, host.__file__, 'stage', '--source', str(source),
                      '--script', str(script), '--language', 'fr']
            results = [json.loads(subprocess.check_output(params + ['--edition', edition], env=env))
                       for edition in ('french-female', 'french-male', 'french-female')]
            self.assertEqual(results[0], results[2])
            self.assertNotEqual(results[0]['request']['path'], results[1]['request']['path'])
            for record in results:
                self.assertEqual(Path(record['script']['path']).read_bytes(), script.read_bytes())
                self.assertEqual(host.load(record['request']['path'])['source_sha256'],host.reference(source)['sha256'])

    def test_accepted_nonseries_audio_and_assembly(self):
        # This isolated local fixture exercises interface and container transport only.
        # It sends no request to a provider and represents no production verification.
        with tempfile.TemporaryDirectory() as temp, patch.object(host,'QUEUE',Path(temp)/'queue'):
            root = Path(temp).resolve()
            run = SimpleNamespace(d=root, state={'narration_language': 'fr'})
            source = root/'source.txt'
            source.write_text('Échantillon.')
            (root/'formatted.txt').write_bytes(source.read_bytes())
            home = host.enqueue('catch-the-sky',source,[source.read_text()],['fr'])
            approval = root/'fixture.json'
            approval.write_text('{"fixture":true}')
            item, = host.prepare(home,'female','testonly','Test fixture',approval)
            attempt_dir = home/item['attempt']
            target = attempt_dir/'test-input.wav'
            with wave.open(str(target),'wb') as f:
                f.setparams((1,2,44100,0,'NONE','not compressed'))
                f.writeframes(b'\x00\x01' * 4410)
            fixture_ref = host.reference(approval)
            state = dict(stage='ACCEPTED_AUDIO',content_approved=True,render_ready=False,
                         playback_observed=True,series='catch-the-sky',use='original',work_id=item['work_id'],
                         language='fr',gender='female',voice_id='testonly',voice_name='Test fixture',
                         provider='elevenlabs',route='chrome_ui',audio_ref=host.reference(target),
                         original_download_ref=fixture_ref,web_observation_ref=fixture_ref,acceptance_ref=fixture_ref,content_review_ref=fixture_ref,
                         playback_observation_ref=fixture_ref,qualifications=[])
            with patch.object(host,'command',return_value=state):
                catch_speech.render(run,lambda x:x)
                before=host.reference(root/'timings.json')
                catch_speech.render(run,lambda x:x)
                self.assertEqual(before,host.reference(root/'timings.json'))
                with wave.open(str(root/'speech.wav')) as track:
                    self.assertEqual(track.getnframes(),round(.35*44100)+4410+round(.80*44100))
                self.assertEqual(host.load(root/'timings.json')['lines'][0]['narration']['acceptance_ref'],fixture_ref)
                for key, value in [('stage','PLANNED'),('playback_observed',False),('content_approved',False)]:
                    with patch.object(host,'command',return_value=dict(state,**{key:value})):
                        with self.assertRaises(host.NarrationPending): host.approved_audio(home)
                derived=dict(state,provenance_kind='DERIVED_EXACT_PCM',parent_downloads=[fixture_ref],derived_provenance_ref=fixture_ref,original_web_download_claimed=False)
                with patch.object(host,'command',return_value=derived):
                    _,metadata=host.approved_audio(home)[0]
                    self.assertEqual(metadata['origin']['kind'],'DERIVED_EXACT_PCM')
                    self.assertIs(metadata['origin']['original_web_download_claimed'],False)
                with patch.object(host,'command',return_value=dict(state,voice_id='different')):
                    with self.assertRaises(ValueError):host.approved_audio(home)
if __name__=='__main__':unittest.main()
