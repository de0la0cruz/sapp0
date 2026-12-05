#!/usr/bin/env python3
"""Add one immutable verified video segment to the existing public Pages host."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import tempfile
from release_originals import api,atomic,RES,REPO,now

def post(endpoint,payload,method='POST'):
    with tempfile.NamedTemporaryFile(mode='w',suffix='.json') as f:
        json.dump(payload,f);f.flush();return api(endpoint,'--method',method,'--input',f.name,timeout=900)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seq',type=int,required=True);p.add_argument('--part',type=int,required=True);a=p.parse_args()
    d=RES/'social/bluesky-threads'/f'{a.seq:03d}';manifest=json.loads((d/'manifest.json').read_text());part=next(x for x in manifest['parts'] if x['part']==a.part);raw=Path(part['path']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=part['sha256'] or len(raw)!=part['bytes']:raise ValueError('Segment differs from verified media')
    if len(raw)>=50_000_000:raise ValueError('Pages test limited to a single <50 MB approved segment')
    name=f'original-thread-media/{a.seq:03d}-part-{a.part:02d}-{part["sha256"]}.mp4';git_sha=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    existing=api(f'repos/{REPO}/git/trees/gh-pages?recursive=1');entry=next((x for x in existing['tree'] if x['path']==name),None)
    if entry and entry['sha']!=git_sha:raise ValueError('Immutable path collision')
    if not entry:
        blob=post(f'repos/{REPO}/git/blobs',{'content':base64.b64encode(raw).decode(),'encoding':'base64'})
        if blob['sha']!=git_sha:raise ValueError('Git blob hash differs from exact segment')
        for attempt in range(4):
            ref=api(f'repos/{REPO}/git/ref/heads/gh-pages');head=ref['object']['sha'];commit=api(f'repos/{REPO}/git/commits/{head}')
            tree=post(f'repos/{REPO}/git/trees',{'base_tree':commit['tree']['sha'],'tree':[{'path':name,'mode':'100644','type':'blob','sha':git_sha}]})
            new=post(f'repos/{REPO}/git/commits',{'message':f'Add verified original {a.seq:03d} video part {a.part} for MIME delivery','tree':tree['sha'],'parents':[head]})
            try:
                post(f'repos/{REPO}/git/refs/heads/gh-pages',{'sha':new['sha'],'force':False},'PATCH');head=new['sha'];break
            except RuntimeError as e:
                # Only retry the known concurrent-ref case, rebuilding over the latest tree.
                if '422' not in str(e) and 'fast forward' not in str(e).lower():raise
                if attempt==3:raise
    else:head=api(f'repos/{REPO}/git/ref/heads/gh-pages')['object']['sha']
    receipt={'state':'PAGES_COMMITTED_AWAITING_HTTP_VERIFY','seq':a.seq,'part':a.part,'path':name,'url':'https://de0la0cruz.github.io/apple-feeds/'+name,'sha256':part['sha256'],'bytes':part['bytes'],'git_blob_sha':git_sha,'commit':head,'committed_at':now(),'policy':'Additive immutable path only; existing feed tree preserved; no force updates.'}
    atomic(d/f'pages-part-{a.part:02d}.json',receipt);print(json.dumps(receipt),flush=True)

if __name__=='__main__':main()
