#!/usr/bin/env python3
"""Add one verified original thread part using ordinary non-force Git transport."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from release_originals import api,atomic,RES,REPO,now

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seq',type=int,required=True);g=p.add_mutually_exclusive_group(required=True);g.add_argument('--part',type=int);g.add_argument('--parts');p.add_argument('--checkout',type=Path,required=True);a=p.parse_args();selected=[a.part] if a.part else [int(x) for x in a.parts.split(',')]
    def git(*args,check=True):
        cmd=['git','-C',str(a.checkout),'-c','credential.helper=','-c','credential.helper=!/opt/homebrew/bin/gh auth git-credential',*args]
        r=subprocess.run(cmd,capture_output=True,text=True,timeout=1200 if args and args[0]=='push' else 120)
        if check and r.returncode:raise RuntimeError(r.stderr[-2000:])
        return r
    if git('remote','get-url','origin').stdout.strip()!='https://github.com/de0la0cruz/apple-feeds.git':raise ValueError('Unexpected repository')
    if git('branch','--show-current').stdout.strip()!='gh-pages' or git('status','--porcelain').stdout.strip():raise ValueError('Requires clean isolated gh-pages checkout')
    git('fetch','origin','gh-pages');pending=int(git('rev-list','--count','origin/gh-pages..HEAD').stdout.strip())
    if pending:
        touched=git('diff','--name-only','origin/gh-pages...HEAD').stdout.splitlines()
        if not touched or any(not x.startswith('original-thread-media/') for x in touched):raise ValueError('Unpublished commits contain unrelated changes')
        git('rebase','origin/gh-pages')
    else:git('merge','--ff-only','origin/gh-pages')
    d=RES/'social/bluesky-threads'/f'{a.seq:03d}';m=json.loads((d/'manifest.json').read_text());parts=[next(x for x in m['parts'] if x['part']==n) for n in selected];added=[]
    if sum(x['bytes'] for x in parts)>150_000_000:raise ValueError('Scoped MIME test exceeds 150 MB')
    for part in parts:
        source=Path(part['path']);raw=source.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=part['sha256'] or len(raw)!=part['bytes'] or len(raw)>=50_000_000:raise ValueError('Unexpected source content or size')
        relative=f'original-thread-media/{a.seq:03d}-part-{part["part"]:02d}-{part["sha256"]}.mp4';part['pages_relative']=relative;target=a.checkout/relative;target.parent.mkdir(exist_ok=True)
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest()!=part['sha256']:raise ValueError('Immutable path collision')
        else:shutil.copyfile(source,target);git('add','--',relative);added.append(relative)
    if added:
        user=api('user');email=f'{user["id"]}+{user["login"]}@users.noreply.github.com'
        git('-c','user.name=Sapp0','-c','user.email='+email,'commit','-m',f'Add verified original {a.seq:03d} video parts for MIME delivery','--',*added)
    if added or pending:
        for attempt in range(4):
            pushed=git('push','origin','HEAD:gh-pages',check=False)
            if pushed.returncode==0:break
            if not any(t in pushed.stderr.lower() for t in ('fetch first','non-fast-forward','remote contains work','cannot lock ref')) or attempt==3:raise RuntimeError(pushed.stderr[-2000:])
            git('fetch','origin','gh-pages');git('rebase','origin/gh-pages')
    head=git('rev-parse','HEAD').stdout.strip()
    for part in parts:
        relative=part['pages_relative'];blob=git('rev-parse','HEAD:'+relative).stdout.strip()
        receipt={'state':'PAGES_COMMITTED_AWAITING_HTTP_VERIFY','seq':a.seq,'part':part['part'],'path':relative,'url':'https://de0la0cruz.github.io/apple-feeds/'+relative,'sha256':part['sha256'],'bytes':part['bytes'],'git_blob_sha':blob,'commit':head,'committed_at':now(),'policy':'Only immutable original-thread-media paths added; ordinary non-force push; concurrent RSS commits preserved by fetch/rebase.'}
        atomic(d/f'pages-part-{part["part"]:02d}.json',receipt);print(json.dumps(receipt),flush=True)

if __name__=='__main__':main()
