#!/usr/bin/env python3
"""Publish owner-authorized verified original MP4s to a separate GitHub release."""
import argparse
import csv
import concurrent.futures
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.parse

RES = Path(__file__).resolve().parents[1]
SOURCE = Path('/Users/edgardelacruz/Desktop/openai-codex-execution-prompt-ag-ng-2/REGEX GENERATIONS/ATHEOLOGY_VIDEO_ESSAYS/GEN_333.v1')
REPO = 'de0la0cruz/apple-feeds'
TAG = 'sapp0-333-original-videos-v1'
STATE = RES/'var/original-release.json'


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):
            h.update(b)
    return h.hexdigest()


def atomic(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.saving-',dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(d,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def api(endpoint,*args,timeout=90):
    r=subprocess.run(['gh','api',endpoint,*args],capture_output=True,text=True,timeout=timeout)
    if r.returncode:raise RuntimeError(r.stderr[-1500:])
    return json.loads(r.stdout) if r.stdout.strip() else None


def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--seq',help='Comma-separated canonical episode numbers');g.add_argument('--all',action='store_true')
    p.add_argument('--workers',type=int,default=3,choices=range(1,5))
    args=p.parse_args()
    with (RES/'social/original-release.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        repo=api(f'repos/{REPO}')
        if repo['private'] or not repo.get('permissions',{}).get('push'):raise ValueError('Expected authorized public repository with push access')
        releases=api(f'repos/{REPO}/releases?per_page=100')
        release=next((x for x in releases if x['tag_name']==TAG),None)
        if release is None:
            payload={'tag_name':TAG,'target_commitish':repo['default_branch'],
                     'name':'Sapp0 — 333 Original Video Essays',
                     'body':'Verified original-language video essays from What Is Atheology: 333 Rhizomes of a Philosophy. AI-narrated philosophical writing; each original preserves its embedded image attribution and no-endorsement statement. Content-addressed MP4 assets. French podcast releases remain separate.',
                     'draft':False,'prerelease':False,'make_latest':'false'}
            with tempfile.NamedTemporaryFile(mode='w',suffix='.json') as f:
                json.dump(payload,f);f.flush();release=api(f'repos/{REPO}/releases','--method','POST','--input',f.name)
        pages=api(f'repos/{REPO}/releases/{release["id"]}/assets?per_page=100','--paginate','--slurp')
        remote={x['name']:x for page in pages for x in page}
        version=lambda q:int(re.search(r'\.v(\d+)\.',q.name)[1])
        index=max((SOURCE/'VIDEOS').glob('INDEX.v*.tsv'),key=version)
        side=index.with_suffix(index.suffix+'.sha256')
        if side.exists() and side.read_text().split()[0]!=digest(index):raise ValueError('Canonical index checksum differs')
        rows={int(x['seq']):x for x in csv.DictReader(index.open(),delimiter='\t')}
        selected=sorted(rows) if args.all else [int(x) for x in args.seq.split(',')]
        state=json.loads(STATE.read_text()) if STATE.exists() else {'schema':'sapp0-original-video-release-v1','repository':REPO,'by_seq':{},'assets':{},'errors':[]}
        state['releases']=[{'tag':TAG,'id':release['id'],'url':release['html_url']}]
        state['source_index']={'path':str(index),'sha256':digest(index)}
        state['authorization']='Owner explicitly approved public hosting of verified original MP4s on this existing host, 2026-12-03.'
        def upload_one(seq):
            key=f'{seq:03d}';row=rows[seq];source=SOURCE/'VIDEOS'/row['file']
            if source.suffix.lower()!='.mp4' or source.parent!=SOURCE/'VIDEOS':raise ValueError('Unexpected source path')
            expected=row['sha256'];name=f'original-{key}-{expected}.mp4';size=int(row['bytes'])
            if source.stat().st_size!=size or digest(source)!=expected:raise ValueError('Canonical video hash/size mismatch')
            asset=remote.get(name)
            incomplete_id=None
            if asset and asset.get('state')=='starter':
                # A timed-out GitHub upload can leave an incomplete placeholder.
                # Preserve it, and use one deterministic recovery name rather than
                # overwriting/deleting anything or creating unlimited retries.
                incomplete_id=asset['id'];name=f'original-{key}-{expected}-recovered-v1.mp4';asset=remote.get(name)
            if asset is None:
                print(json.dumps({'seq':seq,'state':'UPLOADING','bytes':size}),flush=True)
                url=f'https://uploads.github.com/repos/{REPO}/releases/{release["id"]}/assets?name={urllib.parse.quote(name)}'
                # Large verified originals share this host's uplink with narration
                # and other deliveries. Preserve uncertain uploads for reconciliation
                # while allowing a bounded 30-minute transfer on future passes.
                asset=api(url,'--method','POST','-H','Content-Type: video/mp4','--input',str(source),timeout=1800)
            if asset.get('state')!='uploaded' or asset.get('size')!=size or asset.get('digest')!='sha256:'+expected:
                raise ValueError('Remote asset state/size/SHA-256 does not match original; no schedule URL admitted')
            return key,{'seq':seq,'state':'PUBLIC_MEDIA_VERIFIED','sha256':expected,'bytes':size,'asset_name':name,'url':asset['browser_download_url'],'asset_id':asset['id'],'release_tag':TAG,'remote_digest':asset['digest'],'verified_at':now(),'preserved_incomplete_asset_id':incomplete_id,'verification':'Local canonical index SHA-256 equals GitHub server asset digest and size.'}
        for seq in selected:
            key=f'{seq:03d}'
            if state['assets'].get(key,{}).get('state')!='PUBLIC_MEDIA_VERIFIED':
                state['assets'][key]={'seq':seq,'state':'HOSTING_QUEUED','sha256':rows[seq]['sha256'],'bytes':int(rows[seq]['bytes']),'queued_at':now()}
        state['updated_at']=now();atomic(STATE,state)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures={pool.submit(upload_one,seq):seq for seq in selected}
            for future in concurrent.futures.as_completed(futures):
                seq=futures[future];key=f'{seq:03d}'
                try:
                    key,record=future.result();state['assets'][key]=record;state['by_seq'][key]=record['url']
                    print(json.dumps({'seq':seq,'state':'PUBLIC_MEDIA_VERIFIED','asset_id':record['asset_id'],'url':record['url']}),flush=True)
                except Exception as error:
                    state['errors'].append({'seq':seq,'at':now(),'error':str(error),'policy':'Reconcile asset by content-addressed name before retry; never overwrite.'})
                    state['assets'].setdefault(key,{'seq':seq})['state']='UPLOAD_NEEDS_RECONCILIATION'
                    print(json.dumps({'seq':seq,'state':'UPLOAD_NEEDS_RECONCILIATION','error':str(error)}),flush=True)
                    if any(term in str(error).lower() for term in ['rate limit','http 403','http 429']):
                        for waiting in futures:waiting.cancel()
                state['updated_at']=now();state['verified_public_count']=len(state['by_seq']);atomic(STATE,state)
        print(json.dumps({'verified_public_count':len(state['by_seq']),'manifest':str(STATE),'new_remote_social_posts':0}),flush=True)


if __name__=='__main__':main()
