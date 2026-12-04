import json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import narration_queue as q

class QueueGuards(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.db=Path(self.t.name)/'queue.sqlite3'
  self.add('one');self.add('two');self.add('archived','PRESERVED_ARCHIVE');self.add('held','HELD_SOURCE_OR_ALIGNMENT_REVIEW')
 def tearDown(self):self.t.cleanup()
 def add(self,item,state='READY_FOR_OPERATOR_PREPARATION'):
  with q.connect(self.db)as c:c.execute('INSERT INTO assignments VALUES(?,?,?)',(item,json.dumps({'baseline_stage':state}),'basis'))
 def test_duplicate_reservation_idempotent_and_single_slot(self):
  a=q.reserve('one','basis',self.db);b=q.reserve('one','basis',self.db);self.assertEqual(a,b)
  with self.assertRaises(ValueError):q.reserve('two','basis',self.db)
  with q.connect(self.db)as c:self.assertEqual(c.execute('SELECT count(*) FROM events').fetchone()[0],1)
 def test_archived_held_and_stale_assignments_denied(self):
  for item,basis in [('archived','basis'),('held','basis'),('one','stale')]:
   with self.assertRaises(ValueError):q.reserve(item,basis,self.db)
 def test_uncertain_attempt_never_released_or_retried(self):
  a=q.reserve('one','basis',self.db)
  with self.assertRaises(ValueError):q.mark_attempt('one',a['reservation_token'],self.db)
  with q.connect(self.db)as c:c.execute("UPDATE progress SET stage='PLANNED' WHERE id='one'")
  q.mark_attempt('one',a['reservation_token'],self.db)
  for fn,args in [(q.mark_attempt,('one',a['reservation_token'])),(q.release_reservation,('one',a['reservation_token'])),(q.reserve,('one','basis')),(q.reserve,('two','basis'))]:
   with self.assertRaises(ValueError):fn(*args,db=self.db)
  with q.connect(self.db)as c:self.assertEqual(c.execute("SELECT stage FROM progress WHERE id='one'").fetchone()[0],'ATTEMPT_REQUIRES_RECONCILIATION')
 def test_unused_reservation_released_with_history(self):
  a=q.reserve('one','basis',self.db);q.release_reservation('one',a['reservation_token'],self.db)
  b=q.reserve('one','basis',self.db);self.assertNotEqual(a['reservation_token'],b['reservation_token'])
  with q.connect(self.db)as c:self.assertEqual(c.execute('SELECT count(*) FROM events').fetchone()[0],3)
 def test_plan_cannot_reset_attempt_and_import_cannot_reset_review(self):
  for before,after in [('ATTEMPT_REQUIRES_RECONCILIATION','PLANNED'),('READY_FOR_RENDER','IMPORTED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW')]:
   with self.assertRaises(ValueError):q.guard_progress({'stage':before},{'stage':after})
  q.guard_progress({'stage':'ATTEMPT_REQUIRES_RECONCILIATION'},{'stage':'IMPORTED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW'})
 def test_source_sync_preserves_unknown_attempt(self):
  a=q.reserve('one','basis',self.db)
  with q.connect(self.db)as c:c.execute("UPDATE progress SET stage='ATTEMPT_REQUIRES_RECONCILIATION' WHERE id='one'")
  with patch.object(q,'source_rows',return_value=([{'id':'one','baseline_stage':'READY_FOR_OPERATOR_PREPARATION','changed':True}],{})):
   q.sync(self.db)
  with q.connect(self.db)as c:self.assertEqual(c.execute("SELECT stage,token FROM progress WHERE id='one'").fetchone()[:],('ATTEMPT_REQUIRES_RECONCILIATION',a['reservation_token']))
 def test_named_and_recorded_voices_precede_catalog_default(self):
  directory={'voices':[{'language':'en','gender':'female','voice_name':'Default','voice_id':'default'}],'reference':{},'catalog_url':'https://elevenlabs.io/app/voice-library'}
  row={'language':'en','gender':'female'}
  self.assertEqual(q.narrator_for(row,directory)['voice_id'],'default')
  row['evidence']={'voice_name':'Observed','voice_id':'observed'}
  self.assertEqual(q.narrator_for(row,directory)['voice_id'],'observed')
  row['assigned_narrator']={'voice_name':'Specifically assigned without known ID'}
  selected=q.narrator_for(row,directory);self.assertEqual(selected['selection_basis'],'SPECIFIC_NAMED_ASSIGNMENT');self.assertNotIn('voice_id',selected)
 def test_canonical_delivery_outranks_rejected_parent_without_erasing_it(self):
  old={'audio_ref':{'sha256':'rejected'},'content_approved':False}
  accepted={'audio_ref':{'sha256':'canonical'},'content_approved':True,'acceptance_ref':{'sha256':'accepted'},'content_review_ref':{'sha256':'review'}}
  row={'archived_media_ref':{'sha256':'video'},'archived_audio_ref':{'sha256':'canonical'},
       'baseline_stage':'PRESERVED_ARCHIVE','stage':'CORRECTION_TAKE_REQUIRES_REVIEW',
       'reservation_token':'old-token','evidence':old,'attempts':[old,accepted]}
  q.project_archive(row)
  self.assertEqual(row['stage'],'PRESERVED_ARCHIVE');self.assertIsNone(row['reservation_token'])
  self.assertEqual(row['evidence'],accepted);self.assertEqual(row['attempts'],[old,accepted])
  row['evidence']=old;row['attempts']=[old];q.project_archive(row)
  self.assertIsNone(row['evidence']);self.assertEqual(row['stage'],'PRESERVED_ARCHIVE')
 def test_distinct_corrected_take_preserves_old_evidence_until_review(self):
  item=q.key(56,'original','en','female');plan=Path(self.t.name)/'PLAN.json'
  plan.write_text(json.dumps({'input_refs':{'source_ref':{'sha256':'source'},'script_approval_ref':{'sha256':'approval'}}}))
  assignment={'archived_media_ref':None,'source_ref':{'sha256':'source'},'source_approval_ref':{'sha256':'approval'}}
  with q.connect(self.db)as c:c.execute('INSERT INTO assignments VALUES(?,?,?)',(item,json.dumps(assignment),'b'))
  def take(audio,approved=False):return dict(series='gen333',seq=56,use='original',language='en',gender='female',
   stage='READY_FOR_RENDER' if approved else 'IMPORTED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW',plan_ref=q.ref(plan),
   audio_ref={'sha256':audio},content_approved=approved,acceptance_ref={'sha256':'accept'} if approved else None,
   content_review_ref={'sha256':'review'} if approved else None)
  a,b=Path(self.t.name)/'a',Path(self.t.name)/'b'
  with patch.object(q,'verified_intake',return_value=take('old')):q.link_intake(item,a,self.db)
  with patch.object(q,'verified_intake',return_value=take('new')):
   self.assertEqual(q.link_intake(item,b,self.db)['stage'],'CORRECTION_TAKE_REQUIRES_REVIEW')
  with q.connect(self.db)as c:
   self.assertEqual(c.execute('SELECT count(*) FROM attempts').fetchone()[0],2)
   self.assertEqual(json.loads(c.execute('SELECT evidence FROM progress WHERE id=?',(item,)).fetchone()[0])['audio_ref']['sha256'],'old')
  with patch.object(q,'verified_intake',return_value=take('new',True)):q.link_intake(item,b,self.db)
  with patch.object(q,'verified_intake',return_value=take('old')):q.link_intake(item,a,self.db)
  with q.connect(self.db)as c:
   r=c.execute('SELECT * FROM progress WHERE id=?',(item,)).fetchone();self.assertEqual(r['stage'],'READY_FOR_RENDER');self.assertEqual(json.loads(r['evidence'])['audio_ref']['sha256'],'new')

if __name__=='__main__':unittest.main()
