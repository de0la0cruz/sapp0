"""Explicit display-language mapping uses fresh audio times; no source inference."""
import copy
import json
from pathlib import Path
import sys
import unittest
import intake as m
import review as rv
import render
import test_intake

class ParallelCaptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_intake.IntakeTests.setUpClass()

    @classmethod
    def tearDownClass(cls):
        test_intake.IntakeTests.tearDownClass()

    def setUp(self):
        self.fixture = test_intake.IntakeTests()
        self.fixture.setUp()
        self.f = self.fixture

    def tearDown(self):
        self.fixture.tearDown()

    def paired(self):
        _, review = self.f.review_input()
        display = self.f.root / 'french-display.txt'
        display.write_text('Bonjour.\n\nPhoto source.\nSans approbation.')
        d = display.read_text()
        caption = m.read_json(review['caption_ref']['path'])
        caption.update(display_sha256=m.digest(display), display_language='fr', english_display_sha256=m.digest(self.f.script))
        caption['cues'][0].update(display_range=[0,8], english_range=[0,6])
        caption['cues'][1].update(display_range=[10,len(d)], english_range=[8,len(self.f.script.read_text())])
        assets = m.read_json(review['render_spec_ref']['path'])
        assets.update(title='Exemple', title_english='Example', credit_line='Photo source.', no_endorsement_line='Sans approbation.', credit_display_range=[10,len(d)])
        review.update(display_language='fr', display_ref=m.ref(display), english_display_ref=m.ref(self.f.script), caption_ref=m.ref(self.f.js('paired-captions.json',caption)), render_spec_ref=m.ref(self.f.js('paired-assets.json', assets)))
        rp = self.f.js('paired-review.json', review)
        files = rv.load_files(review,self.f.home,self.f.plan)
        return rp, review, files

    def test_english_audio_has_two_exact_display_streams(self):
        rp, review, files = self.paired()
        rv.accept(self.f.home,rp,m.digest(rp))
        state = m.verify(self.f.home)
        self.assertEqual('en',state['language'])
        self.assertEqual('fr',state['display_language'])
        self.assertTrue(state['parallel_english_captions'])
        cues=rv.captions(files['caption'],self.f.plan,state['audio_ref'],state['duration_seconds'],files)
        self.assertEqual('Bonjour.\nHello.',cues[0]['bilingual'])
        self.assertEqual([('fr','original'),('en','english'),('bilingual','bilingual')],render.caption_tracks('fr'))
        english_card=render.parallel_credit(files['render_spec'],cues,files)
        events=render.make_events(files['render_spec'],cues,state['duration_seconds'],'fr',english_card)
        self.assertIn('Exemple\nExample',events[0]['blocks'][0]['text'])
        self.assertIn('Bonjour.\nHello.',events[0]['blocks'][1]['text'])
        self.assertIn('Sans approbation.\nPhoto credit.\nNo endorsement.',events[-1]['blocks'][0]['text'])

    def test_missing_or_changed_parallel_binding_rejected(self):
        _, review, files=self.paired()
        state=m.verify(self.f.home)
        for kind in ['unreviewed_language','language_mismatch','english_hash','english_coverage','old_audio','missing_english']:
            r,f=copy.deepcopy(review),copy.deepcopy(files)
            if kind=='unreviewed_language': del r['display_language']
            elif kind=='language_mismatch': r['display_language']='es'
            elif kind=='english_hash': f['caption']['english_display_sha256']='0'*64
            elif kind=='english_coverage': f['caption']['cues'][1]['english_range'][0]=9
            elif kind=='old_audio': f['caption']['audio_sha256']='0'*64
            elif kind=='missing_english': del f['english']; del f['english_display_ref']
            with self.subTest(kind=kind), self.assertRaises(m.IntakeError):
                rv.validate(r,self.f.plan,state,f)

    def test_legacy_default_language_behavior_is_preserved(self):
        _,r=self.f.review_input()
        f=rv.load_files(r,self.f.home,self.f.plan)
        state=m.verify(self.f.home)
        cues=rv.captions(f['caption'],self.f.plan,state['audio_ref'],state['duration_seconds'],f)
        events=render.make_events(f['render_spec'],cues,12,'en')
        self.assertEqual('Hello.',events[0]['blocks'][1]['text'])
        self.assertEqual('Test',events[0]['blocks'][0]['text'])
        self.assertEqual([('en','original')],render.caption_tracks('en'))
        self.assertEqual([('fr','original'),('en','english'),('bilingual','bilingual')],render.caption_tracks('fr'))

    @unittest.skipUnless(sys.platform=='darwin','Actual AppKit renderer requires macOS')
    def test_actual_bilingual_encode_and_full_decode(self):
        rp,r,f=self.paired()
        rv.accept(self.f.home,rp,m.digest(rp))
        out=self.f.root/'paired-render'
        receipt=render.render(self.f.home,out,'libx264')
        media=m.sealed(Path(receipt['path']))
        self.assertTrue(media['full_decode_verified'])
        self.assertEqual('en',media['language'])
        self.assertEqual('fr',media['display_language'])
        self.assertEqual(['fr','en','bilingual'],media['caption_languages'])
        self.assertIn('Bonjour.',(out/'fr.srt').read_text())
        self.assertIn('Hello.',(out/'en.srt').read_text())
        self.assertIn('Bonjour.\nHello.',(out/'bilingual.srt').read_text())
        self.assertEqual(m.digest(self.f.audio),media['source_audio_ref']['sha256'])
        self.assertFalse(media['publication_ready'])

if __name__=='__main__': unittest.main()
