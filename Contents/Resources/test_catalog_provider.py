"""Provider projection must come from the actual indexed media and its evidence."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import catalog

class ProviderProjection(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.audio=Path(self.tmp.name)/'056_axl-rose.wav';self.audio.write_bytes(b'fixture native PCM')
        self.row={'file':self.audio.name,'voice':'ElevenLabs / Eve - Narrative & Audiobooks',
                  'sha256':hashlib.sha256(self.audio.read_bytes()).hexdigest()}
        self.receipt=self.audio.with_name(self.audio.stem+'.NARRATION.verification.v1.json')
        self.evidence={'schema':'sapp0-provider-narration-verification-v1','seq':56,
                       'provider':'elevenlabs','route':'chrome_ui','voice_id':'actual-catalog-id','voice_name':'Eve',
                       'source_correspondence_from_independent_review':True,
                       'audio_ref':{'path':str(self.audio),'bytes':self.audio.stat().st_size,'sha256':self.row['sha256']}}
    def project(self):
        with patch.object(catalog,'media',return_value=self.audio):
            return catalog.narration_identity(56,self.row,'Arbor')
    def test_indexed_voice_preserved_without_inferred_provider(self):
        x=self.project();self.assertEqual(x['voice'],self.row['voice']);self.assertIsNone(x['provider'])
        self.assertEqual(x['historical_source_voice'],'Arbor');self.assertNotIn('url',x)
    def test_native_wav_verified_provider(self):
        self.receipt.write_text(json.dumps(self.evidence));x=self.project()
        self.assertEqual(x['provider'],'elevenlabs');self.assertEqual(x['voice_id'],'actual-catalog-id')
        self.assertNotIn('publication_ready',x)
    def test_changed_media_does_not_inherit_provider(self):
        self.receipt.write_text(json.dumps(self.evidence));self.audio.write_bytes(b'changed audio')
        self.assertIsNone(self.project()['provider'])
    def test_legacy_remains_readable(self):
        self.row['voice']='Vale';self.assertEqual(self.project()['voice'],'Vale')
        self.row={};self.assertEqual(self.project()['voice'],'Arbor')

if __name__=='__main__':unittest.main()
