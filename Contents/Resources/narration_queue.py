"""Source-bound ElevenLabs work register. No generation, browser control or publication."""
import argparse, collections, datetime, hashlib, importlib.util, json, re, sqlite3, sys, uuid
from pathlib import Path
import catalog
from narration_policy import load_policy

R = Path(__file__).resolve().parent
DB = R / 'var/narration-queue.sqlite3'
INDEX_SHA = '60864ebfd79d76a4fb0584d8e17fc70e81b0a059c1b6b77e7f7027c17153cc06'
BUNDLED = R / 'podcasts/sources'
WORK = Path.home() / 'Documents/Codex/2026-10-29/dow'
SEQUENTIAL = Path.home() / 'vmx/sapp0/PODCASTS_FR_SEQ.v1/PUBLICATION_MANIFEST.json'

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def ref(p):
    p=Path(p).resolve();return dict(path=str(p),sha256=catalog.file_hash(p),bytes=p.stat().st_size)
def pin(r):
    p=Path(r['path']);assert ref(p)==r, 'Changed evidence: '+str(p);return p
def source(r):
    p=BUNDLED/'objects'/r['sha256']
    if not p.is_file():p=Path(r['path'])
    assert catalog.file_hash(p)==r['sha256'] and p.stat().st_size==r['bytes']
    return p
def key(seq,use,language,gender):return f'gen333-{seq:03}-{use}-{language}-{gender}'
def narrator_directory():
    p=R/'governance/narrators.v1.json'
    if not p.is_file():return None
    d=json.loads(p.read_text());assert d['schema']=='sapp0-elevenlabs-narrator-directory-v1' and d['provider']=='ElevenLabs'
    assert d['catalog_url']=='https://elevenlabs.io/app/voice-library'
    pairs=set()
    for v in d['voices']:
        pair=(v['language'],v['gender']);assert pair not in pairs and pair[0] in ('en','fr') and pair[1] in ('female','male')
        assert v['voice_name'].strip() and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',v['voice_id']);pairs.add(pair)
    return dict(d,reference=ref(p))
def narrator_for(item,directory):
    named=item.get('assigned_narrator') or item.get('assigned_voice')
    if named:
        chosen=dict(named) if isinstance(named,dict) else {'voice_name':named}
        return dict(chosen,selection_basis='SPECIFIC_NAMED_ASSIGNMENT',requires_account_confirmation=True)
    observed=item.get('canonical_narration') or item.get('evidence') or {}
    if observed.get('voice_name'):
        return dict(voice_name=observed['voice_name'],voice_id=observed.get('voice_id'),selection_basis='RECORDED_FOR_THIS_TAKE',requires_account_confirmation=True)
    if directory:
        chosen=next((v for v in directory['voices'] if (v['language'],v['gender'])==(item['language'],item['gender'])),None)
        if chosen:return dict(chosen,selection_basis='MATCHED_CATALOG_CHOICE',directory_ref=directory['reference'],catalog_url=directory['catalog_url'],
            audio_generated_for_this_assignment=False,requires_account_confirmation=True)
    return None
def connect(db=DB):
    Path(db).parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(db,timeout=20);c.row_factory=sqlite3.Row
    c.executescript('''CREATE TABLE IF NOT EXISTS assignments(id TEXT PRIMARY KEY,data TEXT NOT NULL,basis TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS progress(id TEXT PRIMARY KEY,stage TEXT NOT NULL,token TEXT,evidence TEXT,updated TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(n INTEGER PRIMARY KEY,id TEXT,action TEXT,data TEXT,at TEXT);
    CREATE TABLE IF NOT EXISTS attempts(path TEXT PRIMARY KEY,id TEXT,verification TEXT,updated TEXT);
    CREATE TABLE IF NOT EXISTS diagnostics(id TEXT,path TEXT,reference TEXT,PRIMARY KEY(id,path));
    CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);''')
    return c
def event(c,item,action,data):c.execute('INSERT INTO events(id,action,data,at) VALUES(?,?,?,?)',(item,action,json.dumps(data),now()))

def source_rows():
    index=BUNDLED/'READINESS_001_333.v4.json';assert catalog.file_hash(index)==INDEX_SHA
    entries=json.loads(index.read_text())['records'];assert {x['seq']for x in entries}==set(range(1,334)) and len(entries)==333
    videos=catalog.table('VIDEOS');audios=catalog.table('AUDIO');essays=catalog.table('ESSAYS');rows=[];verified_archive=0
    for entry in entries:
        seq=entry['seq'];receipt_path=source(entry['receipt']);ready=json.loads(receipt_path.read_text());rec=ready['record']
        assert ready['seq']==seq and ready['result']=='READY_FOR_NARRATION' and rec['narration_voice'] in ('male','female')
        essay=source(rec['transcript']);text=essay.read_text();artist=json.loads(re.search(r'^artist: (".*")$',text,re.M)[1])
        language={'English':'en','French':'fr'}.get(rec['language'],'en')
        switched=rec['language'] not in ('English','French')
        script=source(ready['spoken_english' if switched else 'spoken_original'])
        assert catalog.file_hash(script)==rec['english_spoken_sha256' if switched else 'spoken_sha256'] and script.read_text().strip()
        # The readiness ledger explicitly supersedes older essay-index copies
        # for corrected images/credits. Compare its approved origin, not that
        # older index, before treating a source as changed.
        current=Path(rec['transcript']['path'])
        source_changed=current.is_file() and catalog.file_hash(current)!=rec['transcript']['sha256']
        indexed=catalog.media('ESSAYS',essays.get(seq,{}).get('file'))
        legacy_index_differs=bool(indexed and catalog.file_hash(indexed)!=rec['transcript']['sha256'])
        base=dict(seq=seq,name=artist,series='gen333',work_id=f'{seq:03}',original_language=rec['language'],
            provider='elevenlabs',route='chrome_ui',required_plan='Creator',source_ref=ref(essay),
            source_approval_ref=ref(receipt_path),approved_source_origin_ref=rec['transcript'],legacy_voice=rec['chatgpt_voice'])
        archive=None
        if seq in videos:
            v=videos[seq];p=catalog.media('VIDEOS',v['file'])
            if p and p.stat().st_size==int(v['bytes']) and catalog.file_hash(p)==v['sha256']:
                archive=ref(p);verified_archive+=1
        archived_audio=None;canonical_narration=None
        if archive and seq in audios:
            ar=audios[seq];ap=catalog.media('AUDIO',ar['file'])
            if ap and catalog.file_hash(ap)==ar['sha256']:
                archived_audio=ref(ap)
                identity=catalog.narration_identity(seq,ar,rec['chatgpt_voice'])
                if identity.get('provider'):canonical_narration=identity
        holds=[]
        if source_changed:holds.append('Current source differs from frozen approval; select and review the current source.')
        downstream=['Fresh measured caption alignment follows generation; historical timing is not reusable.']
        if switched:downstream.append('Align the original-language display text and the approved English companion to the new English audio before bilingual final render.')
        original=dict(base,id=key(seq,'original',language,rec['narration_voice']),use='original',language=language,
            gender=rec['narration_voice'],script_ref=ref(script),script_basis='canonical English companion' if switched else 'canonical original spoken stream',
            english_edition_required=switched,new_alignment_required=not bool(archive),source_changed=source_changed,
            generation_source_eligible=not source_changed,source_approval_scope='Frozen readiness approves this exact source and spoken stream; it does not approve new audio.',
            legacy_index_source_differs=legacy_index_differs,alignment_status='PRESERVED_WITH_MEDIA' if archive else 'PENDING_NEW_AUDIO',bilingual_alignment_pending=not bool(archive) and rec['language']!='English',
            display_source_language=rec['language'],english_companion_ref=ref(source(ready['spoken_english'])),downstream_requirements=downstream,
            archived_media_ref=archive,archived_audio_ref=archived_audio,canonical_narration=canonical_narration,hold_reasons=holds,
            baseline_stage='PRESERVED_ARCHIVE' if archive else 'HELD_SOURCE_OR_ALIGNMENT_REVIEW' if holds else 'READY_FOR_OPERATOR_PREPARATION')
        rows.append(original)
        folder=R/'podcasts/episodes'/f'{seq:03}';meta=catalog.load(folder/'script.json',{})
        for gender in ('female','male'):
            audio=catalog.edition(seq,gender);fr=folder/'french.txt'
            valid=fr.is_file() and catalog.file_hash(fr)==meta.get('text_sha256')
            reviewed=meta.get('publication_ready') is True
            held=[]
            if not valid:held.append('French script is absent or differs from its saved review.')
            if not reviewed:held.append('French source/translation content review remains required.')
            rows.append(dict(base,id=key(seq,'podcast','fr',gender),use='podcast',language='fr',gender=gender,
                script_ref=ref(fr) if valid else None,script_basis=meta.get('mode','French preparation required'),
                script_metadata_ref=ref(folder/'script.json') if (folder/'script.json').is_file() else None,
                english_edition_required=False,new_alignment_required=not bool(audio),source_changed=False,
                generation_source_eligible=valid and reviewed,alignment_status='PRESERVED_WITH_MEDIA' if audio else 'PENDING_NEW_AUDIO',bilingual_alignment_pending=False,downstream_requirements=[],
                archived_media_ref=ref(audio) if audio else None,hold_reasons=held,
                baseline_stage=('PRESERVED_ARCHIVE' if reviewed else 'PRESERVED_AWAITING_CONTENT_REVIEW') if audio else
                    'HELD_SOURCE_OR_ALIGNMENT_REVIEW' if held else 'READY_FOR_OPERATOR_PREPARATION'))
    return rows,dict(source_records=333,assignment_count=len(rows),verified_archive_videos=verified_archive,
        verified_archive_french_editions=sum(bool(r['archived_media_ref'])for r in rows if r['use']=='podcast'),
        source_index_ref=ref(index),checked_at=now(),
        canonical_video_index_ref=ref(catalog.latest_data('VIDEOS','INDEX.v*.tsv')),
        approved_english_companion_assignments=sum(r['use']=='original' and r['english_edition_required'] for r in rows),
        source_gated_pending_originals=sum(r['use']=='original' and not r['archived_media_ref'] and bool(r['hold_reasons']) for r in rows),
        downstream_alignment_is_not_generation_gate=True)

def sync(db=DB):
    load_policy();rows,meta=source_rows()
    with connect(db) as c:
        c.execute('BEGIN IMMEDIATE')
        for row in rows:
            data=json.dumps(row,ensure_ascii=False,sort_keys=True);basis=hashlib.sha256(data.encode()).hexdigest()
            c.execute('INSERT INTO assignments VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,basis=excluded.basis',(row['id'],data,basis))
            if row.get('archived_media_ref'):
                c.execute('UPDATE progress SET stage=?,token=NULL,updated=? WHERE id=? AND stage!=?',
                          (row['baseline_stage'],now(),row['id'],row['baseline_stage']))
        c.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',('source_check',json.dumps(meta)))
        event(c,'all','SOURCE_SYNC',meta)
    return meta

def sequential():
    if not SEQUENTIAL.is_file():return None
    d=json.loads(SEQUENTIAL.read_text());takes=[]
    for e in d.get('episodes',[]):
        for t in e.get('elevenlabs_takes',[]):
            p=SEQUENTIAL.parent/t['path']
            takes.append(dict(seq=e.get('seq',e.get('episode','001')),voice=t.get('voice_name'),language=t.get('language'),
                gender=t.get('voice_gender'),stage=t.get('stage'),audio_sha256=t['sha256'],
                file_verified=p.is_file() and catalog.file_hash(p)==t['sha256'],path=str(p)))
    return dict(series='separate sequential French podcast',manifest_ref=ref(SEQUENTIAL),takes=takes,
        included_in_gen333_counts=False,policy='Distinct edition; does not replace a verified archived French edition.')

def project_archive(d):
    """An admitted canonical delivery outranks any preserved parent-attempt state."""
    if not d.get('archived_media_ref'):return d
    d['prior_attempt_progress_stage']=d['stage'];d['stage']=d['baseline_stage'];d['reservation_token']=None
    expected=(d.get('archived_audio_ref') or {}).get('sha256')
    candidates=[d.get('evidence') or {},*d.get('attempts',[])]
    accepted=next((x for x in candidates if expected and x.get('content_approved') is True
        and x.get('audio_ref',{}).get('sha256')==expected and x.get('acceptance_ref') and x.get('content_review_ref')),None)
    d['evidence']=accepted
    return d

def snapshot(db=DB):
    policy=load_policy()
    directory=narrator_directory()
    with connect(db) as c:
        previous=c.execute('SELECT value FROM meta WHERE key=?',('source_check',)).fetchone()
    current=catalog.latest_data('VIDEOS','INDEX.v*.tsv')
    if current and (not previous or json.loads(previous[0]).get('canonical_video_index_ref')!=ref(current)):
        sync(db)
    with connect(db) as c:
        meta=c.execute('SELECT value FROM meta WHERE key=?',('source_check',)).fetchone()
        items=[]
        for r in c.execute('SELECT a.*,p.stage,p.token,p.evidence,p.updated FROM assignments a LEFT JOIN progress p USING(id) ORDER BY a.id'):
            d=json.loads(r['data']);d.update(basis=r['basis'],stage=r['stage'] or d['baseline_stage'],updated=r['updated'],reservation_token=r['token'])
            d['evidence']=json.loads(r['evidence']) if r['evidence'] else None
            if d['evidence'] and d['evidence'].get('audio_ref') and not d['archived_media_ref']:
                d['alignment_status']='RENDER_READINESS_REPORTED_BY_INTAKE' if d['evidence'].get('render_ready') else 'PENDING_MEASURED_ALIGNMENT'
            d['attempts']=[json.loads(x[0]) for x in c.execute('SELECT verification FROM attempts WHERE id=? ORDER BY path',(d['id'],))]
            project_archive(d)
            d['narrator']=narrator_for(d,directory)
            d['diagnostics']=[json.loads(x[0]) for x in c.execute('SELECT reference FROM diagnostics WHERE id=?',(d['id'],))]
            d['can_reserve']=d['stage']=='READY_FOR_OPERATOR_PREPARATION'
            d['next_action']=('Preserve existing media; no paid re-synthesis queued.' if d['stage'].startswith('PRESERVED') else
                'Review source, select the assigned language/gender voice in Chrome, and prepare a source-bound intake request.' if d['can_reserve'] else
                'Continue this reserved preparation; do not submit an unrecorded generation.' if d['stage']=='RESERVED_FOR_PREPARATION' else
                'Reconcile the existing attempt and content evidence; do not generate again.' if d['stage'] in ('ATTEMPT_REQUIRES_RECONCILIATION','DOWNLOADED_AWAITING_REVIEW') or d['evidence'] else
                'Resolve the listed source and fresh-alignment requirements before generation.')
            items.append(d)
    active=[r['id']for r in items if r['stage'] in ('PLANNED','RESERVED_FOR_PREPARATION','ATTEMPT_REQUIRES_RECONCILIATION')]
    candidate=next((r for r in items if r['can_reserve']),None)
    eligible=candidate if not active else None
    if active:
        for r in items:r['can_reserve']=False
    return dict(schema='sapp0-elevenlabs-queue-v1',policy=policy,policy_ref=ref(R/'governance/narration-policy.v1.json'),
        source_check=json.loads(meta[0]) if meta else {},counts=dict(collections.Counter(r['stage']for r in items)),
        items=items,next_eligible=eligible,next_preparation_candidate=candidate,active_reservations=active,sequential_podcast=sequential(),
        narrator_directory=directory,
        generation_automatic=False,rerun_policy='Existing archived or attempted editions cannot be automatically regenerated. Resolve evidence before any separately authorized retry.')

def reserve(item,basis,db=DB):
    load_policy()
    with connect(db) as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM assignments WHERE id=?',(item,)).fetchone()
        if not row or row['basis']!=basis:raise ValueError('Assignment changed; refresh before reserving.')
        data=json.loads(row['data']);prior=c.execute('SELECT * FROM progress WHERE id=?',(item,)).fetchone()
        if prior:
            if prior['stage']=='RESERVED_FOR_PREPARATION':return dict(id=item,stage=prior['stage'],reservation_token=prior['token'])
            raise ValueError('Existing attempt or receipt blocks another reservation.')
        if data['baseline_stage']!='READY_FOR_OPERATOR_PREPARATION':raise ValueError('Preserved or held assignment cannot be queued for generation.')
        if c.execute("SELECT 1 FROM progress WHERE stage IN ('PLANNED','RESERVED_FOR_PREPARATION','ATTEMPT_REQUIRES_RECONCILIATION')").fetchone():raise ValueError('Another preparation or unresolved attempt owns the single operator slot.')
        token=uuid.uuid4().hex;c.execute('INSERT INTO progress VALUES(?,?,?,?,?)',(item,'RESERVED_FOR_PREPARATION',token,None,now()))
        event(c,item,'RESERVED_FOR_PREPARATION',{'basis':basis,'token':token})
        return dict(id=item,stage='RESERVED_FOR_PREPARATION',reservation_token=token)

def mark_attempt(item,token,db=DB):
    with connect(db) as c:
        c.execute('BEGIN IMMEDIATE');p=c.execute('SELECT * FROM progress WHERE id=?',(item,)).fetchone()
        if not p or p['token']!=token or p['stage']!='PLANNED':raise ValueError('Exact prepared intake reservation required; never repeat an uncertain attempt.')
        c.execute('UPDATE progress SET stage=?,updated=? WHERE id=?',('ATTEMPT_REQUIRES_RECONCILIATION',now(),item))
        event(c,item,'ATTEMPT_REQUIRES_RECONCILIATION',{'token':token})
    return dict(id=item,stage='ATTEMPT_REQUIRES_RECONCILIATION')

def release_reservation(item,token,db=DB):
    with connect(db) as c:
        c.execute('BEGIN IMMEDIATE');p=c.execute('SELECT * FROM progress WHERE id=?',(item,)).fetchone()
        if not p or p['token']!=token or p['stage']!='RESERVED_FOR_PREPARATION':raise ValueError('Only an unused preparation reservation can be released.')
        c.execute('DELETE FROM progress WHERE id=?',(item,));event(c,item,'UNUSED_PREPARATION_RELEASED',{'token':token})
    return dict(id=item,stage='READY_FOR_OPERATOR_PREPARATION')

def link_web(item,web_path,db=DB):
    """Operator-recorded observation only. It cannot grant content approval."""
    wr=ref(web_path);w=json.loads(pin(wr).read_text())
    assert w['schema']=='sapp0-elevenlabs-web-observation-v1' and w['provider']=='elevenlabs' and w['route']=='chrome_ui'
    assert w['plan_name']=='Creator' and w['generation_completed'] is True and w['download_clicked'] is True
    for e in w['evidence_refs']:pin(e)
    with connect(db) as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT data FROM assignments WHERE id=?',(item,)).fetchone();assert row
        d=json.loads(row[0]);assert (d['language'],d['gender'])==(w['language'],w['gender'])
        assert not d['archived_media_ref'], 'Preserved media requires a separately authorized replacement edition'
        sessions=[json.loads(pin(x).read_text())for x in w['evidence_refs']]
        s=next(x for x in sessions if x.get('source_script',{}).get('sha256')==w['script_sha256'])
        pin(s['source_script']);download=pin(s['download']);assert catalog.file_hash(download)==w['downloaded_file_sha256']
        assert s['readiness']['sha256']==d['source_approval_ref']['sha256']
        evidence=dict(web_observation_ref=wr,download_ref=ref(download),voice_id=w['voice_id'],voice_name=w['voice_name'],
            script_ref=s['source_script'],observed_at=w['observed_at'],plan_observed=w['plan_name'],content_approved=False)
        prior=c.execute('SELECT * FROM progress WHERE id=?',(item,)).fetchone()
        if prior and prior['evidence']:
            old=json.loads(prior['evidence'])
            if old!=evidence:raise ValueError('Existing receipt differs; never silently replace an attempt.')
            return old
        c.execute('INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?)',(item,'DOWNLOADED_AWAITING_REVIEW',prior['token'] if prior else None,json.dumps(evidence),now()))
        event(c,item,'WEB_DOWNLOAD_LINKED',evidence)
    return evidence

def guard_progress(prior,verified):
    ranks={'RESERVED_FOR_PREPARATION':1,'PLANNED':2,'ATTEMPT_REQUIRES_RECONCILIATION':3,
        'DOWNLOADED_AWAITING_REVIEW':4,'IMPORTED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW':4,'DERIVED_AWAITING_PLAYBACK_AND_CONTENT_REVIEW':4,
        'PLAYBACK_OBSERVED_AWAITING_CONTENT_REVIEW':5,'ACCEPTED_AUDIO':6,'READY_FOR_RENDER':7}
    if prior and ranks.get(prior['stage'],99)>ranks.get(verified['stage'],0):
        raise ValueError('A lower-stage receipt cannot resolve or reset an existing attempt.')

def verified_intake(attempt):
    sys.path.insert(0,str(R/'narration'))
    spec=importlib.util.spec_from_file_location('sapp0_provider_intake',R/'narration/intake.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod.verify(Path(attempt))

def link_intake(item,attempt,db=DB):
    """Use the independent intake verifier, never a UI-provided success flag."""
    verified=verified_intake(attempt);assert verified['series']=='gen333'
    assert item==key(verified['seq'],verified['use'],verified['language'],verified['gender'])
    with connect(db) as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT data FROM assignments WHERE id=?',(item,)).fetchone();assert row
        assignment=json.loads(row[0])
        plan=json.loads(pin(verified['plan_ref']).read_text())
        assert plan['input_refs']['source_ref']['sha256']==assignment['source_ref']['sha256'], 'Intake source differs from assignment'
        attempt_path=str(Path(attempt).resolve())
        prior_attempt=c.execute('SELECT verification FROM attempts WHERE path=?',(attempt_path,)).fetchone()
        if prior_attempt:guard_progress(json.loads(prior_attempt[0]),verified)
        c.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?,?)',(attempt_path,item,json.dumps(verified),now()))
        prior=c.execute('SELECT * FROM progress WHERE id=?',(item,)).fetchone()
        if assignment.get('archived_media_ref'):
            expected=(assignment.get('archived_audio_ref') or {}).get('sha256')
            if (expected and verified.get('content_approved') is True
                and verified.get('audio_ref',{}).get('sha256')==expected
                and verified.get('acceptance_ref') and verified.get('content_review_ref')):
                c.execute('INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?)',(item,assignment['baseline_stage'],None,json.dumps(verified),now()))
            return dict(id=item,stage=assignment['baseline_stage'],additional_attempt_retained=True,
                        canonical_media_preserved=True)
        if prior and prior['stage']=='ATTEMPT_REQUIRES_RECONCILIATION' and verified['stage']=='PLANNED':
            return dict(id=item,stage=prior['stage'],reason='Prepared plan retained; generation has been attempted and awaits its actual download receipt.')
        old=json.loads(prior['evidence'] or '{}') if prior else {}
        oldaudio=old.get('audio_ref',old.get('download_ref',{})).get('sha256')
        changed_audio=oldaudio and oldaudio!=verified.get('audio_ref',{}).get('sha256')
        changed_approval=plan['input_refs']['script_approval_ref']['sha256']!=assignment['source_approval_ref']['sha256']
        if old.get('content_approved') is True and verified.get('content_approved') is not True:
            return dict(id=item,stage=prior['stage'],additional_attempt_retained=True)
        if (changed_audio or changed_approval or prior and prior['stage']=='CORRECTION_TAKE_REQUIRES_REVIEW') and verified.get('content_approved') is True:
            assert verified.get('acceptance_ref') and verified.get('content_review_ref')
            c.execute('INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?)',(item,verified['stage'],prior['token'] if prior else None,json.dumps(verified),now()))
            event(c,item,'INDEPENDENTLY_ACCEPTED_CORRECTION_SELECTED',verified)
            return verified
        if changed_audio or changed_approval:
            # Retain separately verified take evidence without silently replacing
            # the earlier take or clearing a paid-generation duplicate guard.
            c.execute('INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?)',(item,'CORRECTION_TAKE_REQUIRES_REVIEW',prior['token'] if prior else None,json.dumps(old or verified),now()))
            event(c,item,'DISTINCT_CORRECTION_RETAINED',{'attempt_ref':verified['plan_ref'],'changed_audio':bool(changed_audio),'changed_script_approval':changed_approval})
            return dict(id=item,stage='CORRECTION_TAKE_REQUIRES_REVIEW',attempt_stage=verified['stage'])
        if prior and prior['stage']=='CORRECTION_TAKE_REQUIRES_REVIEW':return dict(id=item,stage=prior['stage'])
        guard_progress(prior,verified)
        if prior and prior['evidence']:
            old=json.loads(prior['evidence'])
            oldaudio=old.get('audio_ref',old.get('download_ref',{})).get('sha256')
            if oldaudio and oldaudio!=verified.get('audio_ref',{}).get('sha256'):raise ValueError('Different audio cannot replace an unresolved receipt.')
        if prior and prior['stage']==verified['stage'] and json.loads(prior['evidence'] or '{}')==verified:return verified
        token=prior['token'] if prior else None
        if verified['stage']=='PLANNED' and token is None:
            if c.execute("SELECT 1 FROM progress WHERE id!=? AND stage IN ('PLANNED','RESERVED_FOR_PREPARATION','ATTEMPT_REQUIRES_RECONCILIATION')",(item,)).fetchone():raise ValueError('Another assignment owns the operator slot')
            token=uuid.uuid4().hex
        c.execute('INSERT OR REPLACE INTO progress VALUES(?,?,?,?,?)',(item,verified['stage'],token,json.dumps(verified),now()))
        event(c,item,'INTAKE_VERIFIED',verified)
    return verified

def attach_diagnostic(item,path,db=DB):
    r=ref(path);d=json.loads(pin(r).read_text())
    with connect(db) as c:
        row=c.execute('SELECT data FROM assignments WHERE id=?',(item,)).fetchone();assert row and json.loads(row[0])['seq']==d['seq']
        p=c.execute('SELECT evidence FROM progress WHERE id=?',(item,)).fetchone();assert p
        ev=json.loads(p[0]);assert d['download_ref']['sha256']==ev.get('audio_ref',ev.get('download_ref',{}))['sha256']
        pin(d['download_ref']);note=dict(reference=r,audio_sha256=d['download_ref']['sha256'],holds=d.get('holds',[]),semantic_acceptance=d.get('semantic_acceptance',False))
        c.execute('INSERT OR REPLACE INTO diagnostics VALUES(?,?,?)',(item,str(Path(path).resolve()),json.dumps(note)))
    return note

def reconcile_intakes(db=DB):
    results=[]
    for p in sorted((R/'var/narration-intake/gen333').glob('*/*/*/*/PLAN.json')):
        try:
            d=json.loads(p.read_text());item=key(d['seq'],d['use'],d['language'],d['gender'])
            v=link_intake(item,p.parent,db);results.append(dict(id=item,stage=v['stage']))
        except Exception as e:results.append(dict(attempt=str(p.parent),error=str(e)))
    return results

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['sync','status','reserve','release','mark-attempt','link-web','link-intake','reconcile','diagnostic']);p.add_argument('--id');p.add_argument('--basis');p.add_argument('--token');p.add_argument('--path');a=p.parse_args()
    if a.command=='sync':out=sync()
    elif a.command=='status':out=snapshot()
    elif a.command=='reserve':out=reserve(a.id,a.basis)
    elif a.command=='release':out=release_reservation(a.id,a.token)
    elif a.command=='reconcile':out=reconcile_intakes()
    elif a.command=='diagnostic':out=attach_diagnostic(a.id,Path(a.path))
    elif a.command=='mark-attempt':out=mark_attempt(a.id,a.token)
    elif a.command=='link-web':out=link_web(a.id,Path(a.path))
    else:out=link_intake(a.id,Path(a.path))
    print(json.dumps(out,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
