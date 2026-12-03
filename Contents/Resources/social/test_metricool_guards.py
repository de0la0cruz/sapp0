import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('metricool_ops',Path(__file__).with_name('metricool_ops.py'))
ops=importlib.util.module_from_spec(spec);spec.loader.exec_module(ops)

class Guards(unittest.TestCase):
    def test_only_actual_destination_permalink_hosts(self):
        self.assertTrue(ops.canonical_url('instagram','https://www.instagram.com/reel/DgfzfnuhM95/'))
        self.assertTrue(ops.canonical_url('youtube','https://www.youtube.com/watch?v=VxiR5tm4uNk'))
        self.assertFalse(ops.canonical_url('instagram','https://notinstagram.com/reel/DgfzfnuhM95/'))
        self.assertFalse(ops.canonical_url('youtube','https://example.com/?link=youtube.com/watch?v=VxiR5tm4uNk'))
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.r=Path(self.tmp.name);(self.r/'var').mkdir();self.d=self.r/'social/metricool';self.d.mkdir(parents=True)
        self.patches=[patch.object(ops,'R',self.r),patch.object(ops,'D',self.d)]
        for p in self.patches:p.start()
        (self.r/'var/distribution.json').write_text(json.dumps([{'seq':1,'edition':'female','platform':'Apple Podcasts','state':'PENDING','url':None}]))
    def tearDown(self):
        for p in self.patches:p.stop()
        self.tmp.cleanup()
    def test_unknown_attempt_blocks_resubmission(self):
        (self.d/'002-instagram-request.json').write_text('{"state":"ATTEMPTED"}')
        with self.assertRaisesRegex(ValueError,'reconciled'):ops.prepare(2,'instagram')
    def test_media_transport_hold_prevents_another_route(self):
        (self.d/'244-media-transport-hold.json').write_text('{"state":"HOLD"}')
        with self.assertRaisesRegex(ValueError,'Media transport hold'):ops.prepare(244,'youtube')
        self.assertFalse((self.d/'244-youtube-request.json').exists())
        (self.r/'var/original-release.json').write_text(json.dumps({'assets':{'244':{'state':'PUBLIC_MEDIA_VERIFIED'}}}))
        with patch.object(ops.catalog,'posts_by_episode',return_value={}):self.assertEqual(ops.candidates(),[])
    def test_global_hold_prevents_new_requests_without_blocking_receipts(self):
        (self.d/'global-submission-hold.json').write_text('{"state":"HOLD","mode":"MONTHLY_ENTITLEMENT"}')
        self.assertEqual(ops.candidates(),[])
        with self.assertRaisesRegex(ValueError,'Global submission hold'):ops.prepare(3,'instagram')
        self.assertFalse((self.d/'003-instagram-request.json').exists())
        old={'seq':2,'edition':'video','platform':'Instagram · Edgar','state':'SCHEDULED','url':None,'metricool_id':8,'metricool_uuid':'u'}
        (self.d/'002-instagram-request.json').write_text(json.dumps({'receipt':old}))
        response=self.r/'published.json';response.write_text(json.dumps({'content':[{'type':'text','text':json.dumps({'data':[{'id':8,'uuid':'u','providers':[{'network':'instagram','status':'PUBLISHED','publicUrl':'https://www.instagram.com/reel/example/'}]}]})}]}))
        self.assertEqual(ops.reconcile(response)[0]['state'],'LIVE')
    def test_existing_live_kept_and_other_edition_preserved(self):
        row={'seq':2,'edition':'video','platform':'Instagram · Edgar','state':'LIVE','url':'https://www.instagram.com/reel/example/'};ops.upsert(row)
        with self.assertRaisesRegex(ValueError,'downgrade'):ops.upsert(dict(row,state='SCHEDULED',url=None))
        rows=json.loads((self.r/'var/distribution.json').read_text());self.assertEqual(len(rows),2);self.assertEqual(rows[0]['edition'],'female');self.assertEqual(rows[1],row)
    def test_planner_absence_does_not_clear_attempt(self):
        request={'state':'ATTEMPTED','receipt':{'metricool_id':8,'metricool_uuid':'u'}};path=self.d/'002-instagram-request.json';path.write_text(json.dumps(request))
        response=self.r/'response.json';response.write_text(json.dumps({'content':[{'type':'text','text':'{"data":[]}'}]}))
        self.assertEqual(ops.reconcile(response),[]);self.assertEqual(json.loads(path.read_text()),request)
    def test_published_without_link_stays_unverified(self):
        old={'seq':2,'edition':'video','platform':'Instagram · Edgar','state':'SCHEDULED','url':None,'metricool_id':8,'metricool_uuid':'u'}
        (self.d/'002-instagram-request.json').write_text(json.dumps({'receipt':old}));response=self.r/'response.json'
        response.write_text(json.dumps({'content':[{'type':'text','text':json.dumps({'data':[{'id':8,'uuid':'u','providers':[{'network':'instagram','status':'PUBLISHED'}]}]})}]}))
        result=ops.reconcile(response);self.assertEqual(result[0]['state'],'PUBLISHED · LINK PENDING');self.assertIsNone(result[0]['url'])

    def test_stale_planner_preserves_both_live_records(self):
        for state in ['PENDING','PUBLISHING','PUBLISHED','ERROR']:
            with self.subTest(state=state):
                old={'seq':2,'edition':'video','platform':'Instagram · Edgar','state':'LIVE','url':'https://www.instagram.com/reel/example/','metricool_id':8,'metricool_uuid':'u','last_observation_ref':'verified-publication.json','provider_status':[{'network':'instagram','status':'PUBLISHED','publicUrl':'https://www.instagram.com/reel/example/'}]}
                ops.upsert(old)
                path=self.d/'002-instagram-request.json';path.write_text(json.dumps({'state':'LIVE','receipt':old}))
                response=self.r/'stale-response.json';response.write_text(json.dumps({'content':[{'type':'text','text':json.dumps({'data':[{'id':8,'uuid':'u','providers':[{'network':'instagram','status':state}]}]})}]}))
                result=ops.reconcile(response)[0]
                self.assertEqual(result['state'],'LIVE');self.assertEqual(result['url'],old['url'])
                self.assertEqual(result['last_observation_ref'],'verified-publication.json')
                self.assertEqual(result['latest_provider_observation']['providers'][0]['status'],state)
                self.assertEqual(json.loads(path.read_text())['receipt'],result)
                rows=json.loads((self.r/'var/distribution.json').read_text())
                self.assertEqual(next(x for x in rows if x['edition']=='video'),result)

    def test_rejected_creation_receipt_replay_leaves_request_unchanged(self):
        old={'seq':2,'edition':'video','platform':'Instagram · Edgar','state':'LIVE','url':'https://www.instagram.com/reel/example/','metricool_id':8,'metricool_uuid':'u'}
        ops.upsert(old);request={'state':'LIVE','receipt':old}
        path=self.d/'002-instagram-request.json';path.write_text(json.dumps(request))
        response=self.r/'create-response.json';response.write_text(json.dumps({'content':[{'type':'text','text':json.dumps({'data':{'id':8,'uuid':'u','draft':False,'providers':[{'network':'instagram'}]}})}]}))
        with self.assertRaisesRegex(ValueError,'downgrade'):ops.receipt(2,'instagram',response)
        self.assertEqual(json.loads(path.read_text()),request)

if __name__=='__main__':unittest.main()
