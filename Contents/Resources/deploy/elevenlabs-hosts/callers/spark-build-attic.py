#!/usr/bin/env python3
"""Isolated three-capsule build; never imports or invokes publishing/UI helpers."""
import datetime, hashlib, html, importlib.util, json, re, shutil, unicodedata
from pathlib import Path
# sapp0-elevenlabs-host-hook-v1
import os, sys
_portable = Path.home()/'Library/Application Support/Sapp0/Narration Runtime/current'
_desktop = Path.home()/'Desktop/Sapp0.app/Contents/Resources'
_resources = Path(os.environ.get('SAPP0_RESOURCES', _desktop if (_desktop/'deploy/elevenlabs-hosts/spark_sources.py').is_file() else _portable))
sys.path.insert(0,str(_resources/'deploy/elevenlabs-hosts'))
from spark_sources import archived_entry, locate as locate_spark_source
ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent/'spark-attic-shakespeare-11241-11250'
SOURCE=locate_spark_source(Path('/Users/edgardelacruz/Library/Mobile Documents/com~apple~CloudDocs/AGNG Spark/AGNG Spark MC0 RESUME 1000001 20261108T222000Z/direct-draft-batch-011251-011260-20261112T131022Z/AGNG_SPARK_CAPSULES_0011251-0011260.txt'), '8d67eba1239e5c193647d6270f69629b9d892c1aa5d99ec8524ea367e503a38f')
STAGE=Path('/Users/edgardelacruz/Library/Mobile Documents/com~apple~CloudDocs/AGNG2/Future Posting/AGNG-SPARK-0011251-0011253-Attic-Shakespearean')
IDS=('0011251','0011252','0011253')
PLATFORMS=('facebook','instagram','threads','x','truth-social')
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')

def main():
    archived_entry(STAGE)
    core=ROOT/'renderer_core.py'
    if not core.exists():shutil.copy2(BASE/'render_attic_shakespearean.py',core)
    original_renderer_sha=sha(BASE/'render_attic_shakespearean.py')
    spec=importlib.util.spec_from_file_location('spark_new_three_renderer',core)
    renderer=importlib.util.module_from_spec(spec);spec.loader.exec_module(renderer)
    renderer.ROOT=ROOT;renderer.SOURCE=SOURCE;renderer.STAGE=STAGE
    original_hash=sha(SOURCE)
    assert original_hash=='8d67eba1239e5c193647d6270f69629b9d892c1aa5d99ec8524ea367e503a38f'
    STAGE.mkdir(parents=True,exist_ok=True)
    shutil.copy2(SOURCE,STAGE/SOURCE.name)
    assert sha(STAGE/SOURCE.name)==original_hash
    entries={}
    for m in re.finditer(r'^SPARK-DRAFT-(\d+) — ([^\n]+)\n\n(.*?)(?=\nSPARK-DRAFT-|\Z)',SOURCE.read_text(),re.M|re.S):
        cid,title,rest=m.groups();body,notes=rest.split('\n\nSource:',1)
        entries[cid]={'original_title':title,'original_body':body.strip(),'notes':'Source:'+notes.strip(),'raw':m.group(0).strip()+'\n'}
    greek=json.loads((ROOT/'translations.json').read_text());english=json.loads((ROOT/'english-adaptations.json').read_text())
    assert set(greek)==set(english)==set(IDS) and set(IDS)<=set(entries)
    for cid in IDS:
        entries[cid].update(english[cid])
        g,e=greek[cid],english[cid]
        cap='ATTIC GREEK\n'+g['title']+'\n\n'+g['body']+'\n\nSHAKESPEAREAN ENGLISH\n'+e['title']+'\n\n'+e['body']+'\n\nOriginal fiction · Literary adaptations · Synthetic narration.'
        assert len(cap)<=2200 and len(cap.encode('utf-8'))<=2200,(cid,len(cap),len(cap.encode()))
    font=renderer.ImageFont.truetype(renderer.FONT,36);missing=font.getmask(chr(0x10FFFF));missing=(missing.size,bytes(missing))
    for char in set(''.join(v['title']+v['body'] for v in list(greek.values())+list(english.values()))):
        if not char.isspace():
            mask=font.getmask(char);assert (mask.size,bytes(mask))!=missing,repr(char)
    for name in ('translations.json','english-adaptations.json','greek-source-notes.md','english-source-notes.md','local-publication-reconciliation.json','semantic-coverage.json','build.py','renderer_core.py'):
        shutil.copy2(ROOT/name,STAGE/name)
    shutil.copytree(ROOT/'research',STAGE/'research',dirs_exist_ok=True)
    art=json.loads((renderer.ART/'art_credits.json').read_text())['images'][2]
    art={**art,'date':'1884','artist':'Gustave Doré','local_source_path':str(renderer.ART/'art'/art['local'])}
    assert sha(renderer.ART/'art'/art['local'])==art['sha256']
    results=[]
    for cid in IDS:
        result=renderer.render(cid,entries[cid],greek[cid],original_hash,art)
        folder=STAGE/cid
        counts={}
        full=(folder/'caption-full.txt').read_text().rstrip('\n')
        for platform in PLATFORMS:
            texts=[p.read_text().rstrip('\n') for p in sorted(folder.glob('caption-'+platform+'-*.txt'))]
            assert ' '.join(re.sub(r'^\[\d+/\d+\] ','',p) for p in texts).split()==full.split()
            counts[platform]={'parts':len(texts),'character_counts':[len(t) for t in texts],'utf8_byte_counts':[len(t.encode('utf-8')) for t in texts]}
        assert counts['instagram']['parts']==1 and counts['instagram']['utf8_byte_counts'][0]<=2200
        result.update(caption_utf8_bytes=len(full.encode()),instagram_create_guard_passed=True)
        renderer.savejson(folder/'verification.json',result)
        results.append(result);save(STAGE/'render-progress.json',results)
        print(json.dumps({'id':cid,'final':'verified','caption_counts':counts}),flush=True)
    ledger_path=STAGE/'publication-ledger.json'
    if not ledger_path.exists():
        ledger={'schema_version':1,'scope':'Only three new Attic Greek/Shakespearean English capsules0011251–0011253; no publication inferred from rendering.','package':str(STAGE),'created_at':now(),'updated_at':now(),'capsules':{}}
        for cid,result in zip(IDS,results):
            folder=STAGE/cid
            capsule={'asset_path':result['video'],'asset_sha256':result['video_sha256'],'duration_seconds':result['duration_seconds'],'platforms':{}}
            for platform in PLATFORMS:
                capsule['platforms'][platform]={'parts':{str(i):{'caption_path':str(p),'caption_sha256':sha(p),'status':'staged','staged_at':now(),'attempted_at':None,'shared_at':None,'verified_at':None,'verified_urls':[],'events':[]} for i,p in enumerate(sorted(folder.glob('caption-'+platform+'-*.txt')),1)}}
            ledger['capsules'][cid]=capsule
        save(ledger_path,ledger)
    else:
        ledger=json.loads(ledger_path.read_text())
        assert set(ledger['capsules'])==set(IDS)
        for cid,result in zip(IDS,results):assert ledger['capsules'][cid]['asset_sha256']==result['video_sha256']
    save(STAGE/'render-verification.json',{'completed_at_utc':now(),'count':3,'source_sha256':original_hash,'original_unchanged':sha(SOURCE)==original_hash,'all_video_decodes_passed':True,'all_full_adaptations_spoken_and_captioned':True,'all_ig_captions_within_observed_create_guard':True,'duration_seconds':sum(r['duration_seconds'] for r in results),'video_bytes':sum(r['bytes'] for r in results),'records':results})
    save(STAGE/'campaign.json',{'schema_version':1,'id':'spark-attic-shakespeare-11251-11253','name':'SPARK11251–11253 · Attic Greek + Shakespearean English','capsules':list(IDS),'package':str(STAGE),'status':'staged_not_published','source_sha256':original_hash,'publication_ledger':'publication-ledger.json','independent_s26_audit':False})
    (STAGE/'README.txt').write_text('AGNG SPARK0011251–0011253 — separate bilingual continuation\nThree original fictional stories, with complete new Attic Greek and Shakespearean-style English readings over public-domain Gustave Doré artwork. Synthetic approximate Ancient Greek pronunciation and modern British English voice; no historical-voice claim.\nOriginal ten-story manuscript is preserved byte for byte. Source metadata and NOT_S26_AUDITED / NOT_FORMALLY_ADMITTED labels remain intact. Literary adaptation and rendering checks do not establish formal audit acceptance.\nEvery MP4 contains both readings and timed burned-in captions; SRT/VTT and exact full public captions are included. All three Instagram captions fit2200 characters and2200 UTF-8 bytes on the observed creation path without truncation. X/Threads/Truth captions preserve all words in ordered parts.\nNo social submission occurred during this build. Local records contained no11251–53 release; remote accounts still require reconciliation before publishing. All new ledger entries are staged.\nOpen index.html for the local player. Matching local iCloud bytes are verified; remote iCloud synchronization is not independently verified.\n')
    cards=[]
    for cid,result in zip(IDS,results):
        name=Path(result['video']).name
        cards.append('<article><h2>'+html.escape(cid+' · '+english[cid]['title'])+'</h2><video controls preload="none" poster="'+cid+'/preview-greek.jpg"><source src="'+cid+'/'+name+'" type="video/mp4"><track kind="subtitles" src="'+cid+'/'+name.replace('.mp4','.vtt')+'" srclang="grc" label="Attic Greek + English"></video><details><summary>Full bilingual caption</summary><pre>'+html.escape((STAGE/cid/'caption-full.txt').read_text())+'</pre></details><p><a href="'+cid+'/english-original.txt">Original story and provenance</a></p></article>')
    (STAGE/'index.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SPARK11251–11253 · Bilingual readings</title><style>body{max-width:1100px;margin:40px auto;padding:24px;background:#101b25;color:#f0e8d8;font:17px/1.6 system-ui}h1,h2{font-family:Georgia}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:28px}video{width:100%;background:#000}pre{white-space:pre-wrap;font:16px/1.6 system-ui}a{color:#e2c692}</style><h1>Three stories. Two complete readings.</h1><p>Attic Greek and Shakespearean-style English adaptations. Original fiction, synthetic narration and public-domain Doré artwork. Staged media; no publication or formal S26 audit is claimed.</p><main>'+''.join(cards)+'</main></html>')
    assert sha(SOURCE)==original_hash and sha(BASE/'render_attic_shakespearean.py')==original_renderer_sha
    files=[{'relative_path':str(p.relative_to(STAGE)),'sha256':sha(p),'bytes':p.stat().st_size} for p in sorted(STAGE.rglob('*')) if p.is_file() and p.name!='package-manifest.json']
    save(STAGE/'package-manifest.json',{'icloud_bundle':str(STAGE),'source_sha256':original_hash,'count':3,'files':files,'remote_sync_verified':False})
    print(json.dumps({'status':'package_complete','package':str(STAGE),'capsules':list(IDS),'source_unchanged':True,'published':0}),flush=True)
if __name__=='__main__':main()
