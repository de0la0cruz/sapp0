import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parent))
import reconcile_bluesky_thread as b
import metricool_ops as ops

class ThreadReceipts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.r=Path(self.tmp.name);(self.r/'var').mkdir();self.d=self.r/'social/bluesky-threads/002';self.d.mkdir(parents=True)
        self.patches=[patch.object(b,'R',self.r),patch.object(ops,'R',self.r)]
        for p in self.patches:p.start()
        (self.d/'manifest.json').write_text(json.dumps({'parts':[{'text':'one'},{'text':'two'}]}));(self.d/'draft-verification.json').write_text('{"uuid":"thread"}')
        self.post={'id':1,'uuid':'thread','text':'one','publicationDate':{},'providers':[{'network':'bluesky','status':'PUBLISHED','publicUrl':'https://bsky.app/profile/example.bsky.social/post/one'}],'descendants':[{'id':2,'parentId':1,'text':'two','providers':[{'network':'bluesky','status':'ERROR','detailedStatus':'Account video limit'}]}]}
    def tearDown(self):
        for p in self.patches:p.stop()
        self.tmp.cleanup()
    def record(self):
        response=self.r/'response.json';response.write_text(json.dumps({'content':[{'type':'text','text':json.dumps({'data':[self.post]})}]}));return b.reconcile(2,response)
    def test_partial_thread_is_never_live(self):
        result=self.record();self.assertEqual(result['state'],'PARTIALLY PUBLISHED');self.assertEqual(result['published_parts'],1);self.assertEqual(result['parts'][1]['detail'],'Account video limit')
    def test_every_part_requires_canonical_published_url(self):
        self.post['descendants'][0]['providers'][0]={'network':'bluesky','status':'PUBLISHED'};self.assertEqual(self.record()['state'],'PARTIALLY PUBLISHED')
        self.post['descendants'][0]['providers'][0]['publicUrl']='https://bsky.app/profile/example.bsky.social/post/two';self.assertEqual(self.record()['state'],'LIVE')
    def test_broken_chain_is_not_recorded(self):
        self.post['descendants'][0]['parentId']=99
        with self.assertRaisesRegex(ValueError,'parent chain'):self.record()
        self.assertFalse((self.r/'var/distribution.json').exists())

if __name__=='__main__':unittest.main()
