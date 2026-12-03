"""Reconcile verified deliveries with the action register and the two public French feeds."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from catalog import ARCHIVE, HERE, FILES, edition, file_hash, load, table
from archive import SOURCE, copy, latest

sys.path.insert(0,str(HERE/'governance'))
from intake import default_data, initialize, record
from ledger_sync import sync

def atomic(path,data):
    temp=path.with_name('.'+path.name+'.'+str(os.getpid()))
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2))
    os.replace(temp,path)

def events():
    for script_file in sorted((HERE/'podcasts/episodes').glob('*/script.json')):
        n=int(script_file.parent.name)
        for typ in ['script','female','male']:
            rec=script_file.parent/(typ+'.json')
            if not rec.is_file():continue
            if typ!='script' and not edition(n,typ):continue
            label='French translation' if typ=='script' else 'French '+typ+' audio'
            yield rec, f'Episode {n:03d} {label} production receipt recorded.', 'POD-FR'
    for rec in (FILES/'feed-receipt.json',FILES/'distribution.json',FILES/'llama-review.json',FILES/'limits.json'):
        if rec.is_file():yield rec,rec.stem+' register updated.', 'PUB-333'
    for rec in (HERE/'social/metricool').glob('*-response.json'):
        yield rec,'Publisher response recorded for '+rec.stem+'.','PUB-333'
    for asset in load(FILES/'original-release.json',{}).get('assets',{}).values():
        if asset.get('state')!='PUBLIC_MEDIA_VERIFIED':continue
        digest=asset['sha256']
        if len(digest)!=64 or not all(c in '0123456789abcdef' for c in digest):continue
        if asset.get('remote_digest')!='sha256:'+digest or not asset.get('url'):continue
        n=int(asset['seq'])
        evidence=FILES/'original-host-receipts'/f'{n:03d}-{digest}.json'
        if not evidence.exists():
            evidence.parent.mkdir(exist_ok=True)
            atomic(evidence,asset)
        yield evidence,f'Episode {n:03d} original MP4 verified on the public media host.','PUB-333'
    for area in ('VIDEOS','ESSAYS','AUDIO','POSTING'):
        pattern='PUBLICATION_MANIFEST.v*.json' if area=='POSTING' else 'INDEX.v*.tsv'
        opts=list((ARCHIVE/area).glob(pattern))
        if opts:yield latest(ARCHIVE/area,pattern),area+' canonical index recorded.', 'GEN-333'
    for rec in (ARCHIVE.parent/'French YouTube Podcasts').glob('*/*.json'):
        yield rec,'Verified French YouTube podcast video packaged.', 'POD-FR'
    for rec in (HERE/'originals/responses').glob('*.json'):
        yield rec, 'Original narration listening decision recorded.', 'GEN-333'
    if (HERE/'podcasts/evidence').is_dir():
        for rec in (HERE/'podcasts/evidence').glob('*.json'):yield rec,'Podcast independent quality check recorded.','POD-FR'

def register():
    with initialize(default_data()) as con:
        seen={r[0] for r in con.execute('select event_id from events')}
    for path,label,task in events():
        relative=path.relative_to(HERE).as_posix()
        key=hashlib.sha256((relative+':'+file_hash(path)).encode()).hexdigest()
        event='receipt-'+key
        if event not in seen:
            record(label,kind='action',task_id=task,event_id=event,state='verified',actor='runtime',evidence=relative)
            seen.add(event)
    root=HERE.parents[1]
    ref=subprocess.run(['git','-C',str(root),'rev-parse','HEAD'],capture_output=True,text=True)
    if ref.returncode==0:
        commit=ref.stdout.strip()
        if 'git-'+commit not in seen:record('Versioned Sapp0 app revision recorded.',kind='action',actor='runtime',state='verified',task_id='SAPP0',event_id='git-'+commit,evidence='git commit '+commit)

def fresh_archive():
    for area in ('VIDEOS','AUDIO','ESSAYS','POSTING'):
        folder=SOURCE/area
        if not folder.is_dir():continue
        rows=table(area) if area!='POSTING' else {}
        for r in rows.values():
            name=r.get('file')
            if name and Path(name).name==name and not (ARCHIVE/area/name).exists() and (folder/name).is_file():
                if file_hash(folder/name)!=r['sha256']:raise ValueError('New delivery hash mismatch '+name)
        for path in sorted(folder.iterdir(),key=lambda p:(p.name.startswith('INDEX.'),p.suffix=='.sha256')):
            if path.is_file() and not path.name.startswith('.') and not (ARCHIVE/area/path.name).exists():copy(path,ARCHIVE/area/path.name)

def eligible():
    eligible_ids={}
    for p in (HERE/'podcasts/episodes').glob('*/script.json'):
        s=load(p,{})
        if s.get('mode')!='canonical French' and s.get('publication_ready') is not True:continue
        n=s['seq']
        if all(edition(n,v) for v in ('male','female')):
            eligible_ids[n]=[load(p.parent/(v+'.json'))['sha256'][:12] for v in ('female','male')]
    return eligible_ids

def feed_due():
    stamped=load(FILES/'feed-receipt.json',{}).get('feed_episodes',[])
    old={x['seq']:[x[v].rsplit('-',1)[-1].split('.')[0] for v in ('female','male')] for x in stamped}
    current=eligible()
    public_count=sum(1 for r in load(FILES/'original-release.json',{}).get('assets',{}).values() if r.get('state')=='PUBLIC_MEDIA_VERIFIED')
    prior=load(FILES/'feed-receipt.json',{})
    contact=load(FILES/'public-feed-contact.json',{}).get('approved_public_email') or ''
    fingerprint=hashlib.sha256(contact.encode()).hexdigest()
    return bool(current) and (current!=old or public_count!=prior.get('originals_public',0) or fingerprint!=prior.get('public_email_fingerprint'))

def loop():
    import fcntl
    FILES.mkdir(exist_ok=True)
    with (FILES/'supervision.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        publication=None; mirror=None; last_feed=float('-inf');last_mirror=float('-inf')
        while True:
            cycle={'updated':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':os.getpid()}
            try:
                fresh_archive();register()
                from follow_session import follow
                follow()
                from reports import render
                render()
                if publication is not None and publication.poll() is not None:
                    cycle['feed_last_exit']=publication.returncode;publication=None
                now=time.monotonic()
                if publication is None and now-last_feed>=150 and feed_due():
                    with (FILES/'feed-build.log').open('ab') as out:
                        publication=subprocess.Popen([sys.executable,str(HERE/'distribution/publish.py')],stdout=out,stderr=out)
                    last_feed=now
                icloud=HERE/'icloud.py'
                if icloud.is_file() and (FILES/'icloud-enabled').exists() and now-last_mirror>=480 and (mirror is None or mirror.poll() is not None):
                    with (FILES/'icloud.log').open('ab') as out:
                        mirror=subprocess.Popen([sys.executable,str(icloud),'--incremental','--git-bundle'],stdout=out,stderr=out)
                    last_mirror=now
                cycle['feed_upload_active']=publication is not None
                cycle['chain']=sync(default_data(),limit=32)
            except Exception as exc:
                cycle['issue']=str(exc)[:500]
            atomic(FILES/'supervision.json',cycle)
            time.sleep(15)
if __name__=='__main__':loop()
