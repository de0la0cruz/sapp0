"""Append-only listening attestations. Parent server enforces loopback Host and Origin."""
from pathlib import Path
import json,hashlib,datetime,os,re
ROOT=Path(__file__).resolve().parent
ORIGIN_ROOT=Path('/Users/edgardelacruz/Desktop/Sapp0.app/Contents/Resources/originals')
PLAN=ROOT/'RESUME_PLAN.v1.json'
PLAN_SHA='dca93402bcf2dca654c353470951f43e2b1e442fd694c4dee4595d0968bb60d1'
def ref(p):
 if p.is_symlink() or not p.is_file():raise ValueError('UNSAFE_FILE')
 h=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return {'path':str(p),'sha256':h.hexdigest(),'bytes':p.stat().st_size}
def resolved_reference_path(r):
 original=Path(r['path'])
 try:relative=original.relative_to(ORIGIN_ROOT)
 except ValueError:return original,False
 if '..'in relative.parts:raise ValueError('UNSAFE_RELATIVE_PATH')
 p=ROOT/relative
 for item in (p,*p.parents):
  if item==ROOT.parent:break
  if item.is_symlink():raise ValueError('SYMLINK_IN_PACKET_PATH')
 p.resolve().relative_to(ROOT.resolve())
 return p,True
def pin(r):
 p,_=resolved_reference_path(r);actual=ref(p)
 if actual['sha256']!=r['sha256']or actual['bytes']!=r['bytes']:raise ValueError('REFERENCE_CHANGED')
 return p
def entries():
 if ref(PLAN)['sha256']!=PLAN_SHA:raise ValueError('PLAN_CHANGED')
 return json.loads(PLAN.read_text())['next_review_packets']
def packet(review_id):
 if not isinstance(review_id,str)or not re.fullmatch(r'credit-(141|147|187)-v1',review_id):raise ValueError('UNKNOWN_REVIEW')
 entry=next(x for x in entries()if x['review_id']==review_id);p=pin(entry['packet_ref']);d=json.loads(p.read_text());return entry,d

def snapshot():
 items=[]
 for e in entries():
  _,d=packet(e['review_id']);items.append({'review_id':d['review_id'],'seq':d['seq'],'seconds':d['seconds'],'packet_sha256':e['packet_ref']['sha256'],'audio_sha256':d['original_recording_ref']['sha256'],'script':pin(d['script_ref']).read_text(),'instruction':d['instruction'],'state':d['state'],'source_correspondence_accepted':False,'release_authorized':False})
 return {'schema':'sapp0-original-listening-queue-v1','items':items,'no_automatic_release':True}
def playback(review_id):
 _,d=packet(review_id);p=pin(d['playback_ref']);p.relative_to(ROOT);return p

def record_decision(data):
 if not isinstance(data,dict)or set(data)-{'review_id','packet_sha256','decision','listened_full_clip','compared_exact_script','request_id','note'}:raise ValueError('INVALID_REQUEST')
 entry,d=packet(data['review_id'])
 if data.get('packet_sha256')!=entry['packet_ref']['sha256']:raise ValueError('STALE_PACKET')
 decision=data.get('decision');request_id=data.get('request_id')
 if decision not in d['allowed_decisions']or not isinstance(request_id,str)or not re.fullmatch(r'[a-f0-9]{32}',request_id):raise ValueError('INVALID_DECISION')
 if type(data.get('listened_full_clip'))is not bool or type(data.get('compared_exact_script'))is not bool:raise ValueError('INVALID_ATTESTATION')
 if decision=='content_matches_script'and not(data['listened_full_clip']and data['compared_exact_script']):raise ValueError('LISTENING_AND_COMPARISON_REQUIRED')
 note=data.get('note','')
 if not isinstance(note,str)or len(note)>2000 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',note):raise ValueError('INVALID_NOTE')
 for k in('native_copy_ref','playback_ref','script_ref'):pin(d[k])
 if d['native_copy_ref']['sha256']!=d['original_recording_ref']['sha256']or d['native_copy_ref']['bytes']!=d['original_recording_ref']['bytes']:raise ValueError('NATIVE_COPY_BINDING')
 external=[]
 for k in('original_recording_ref','source_experiment_ref','source_expansion_map_ref'):
  original,_=resolved_reference_path(d[k]);available=original.is_file()
  if available:pin(d[k])
  external.append({'key':k,'ref':d[k],'reverified_on_this_host':available})
 # No transcript, credential or executable parameter is accepted from the request.
 root=ROOT/'responses'
 if root.is_symlink():raise ValueError('UNSAFE_RESPONSE_DIR')
 root.mkdir(mode=0o700,exist_ok=True);dest=root/(request_id+'.json')
 payload_sha=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 if dest.exists():
  old=json.loads(dest.read_text())
  if old.get('request_payload_sha256')!=payload_sha:raise ValueError('IDEMPOTENCY_CONFLICT')
  return {'receipt_id':request_id,'receipt_sha256':ref(dest)['sha256'],'decision':old['decision'],'release_authorized':False,'reused':True}
 result={'schema':'agng-bound-operator-listening-response-v1','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'actor':'local_operator_response','review_id':d['review_id'],'seq':d['seq'],'decision':decision,'operator_attests_listened_full_clip':data['listened_full_clip'],'operator_attests_compared_exact_script':data['compared_exact_script'],'note':note,'packet_ref':entry['packet_ref'],'original_recording_ref':d['original_recording_ref'],'playback_ref':d['playback_ref'],'script_ref':d['script_ref'],'request_payload_sha256':payload_sha,'machine_verified_listening':False,'acoustic_voice_identity_verified':False,'source_correspondence_accepted':False,'release_authorized':False,'independent_review_required':True,'external_references':external,'external_references_reverified':all(x['reverified_on_this_host']for x in external),'physical_finalization_scope':'STUDIO_ONLY_UNTIL_EXTERNAL_PINS_REVERIFIED'}
 blob=(json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode();fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb')as f:f.write(blob);f.flush();os.fsync(f.fileno())
 rr=ref(dest);side=dest.with_name(dest.name+'.sha256');side.open('x').write(rr['sha256']+'  '+dest.name+'\n')
 return {'receipt_id':request_id,'receipt_sha256':rr['sha256'],'decision':decision,'release_authorized':False,'reused':False}
