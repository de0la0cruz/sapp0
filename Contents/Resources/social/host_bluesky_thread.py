#!/usr/bin/env python3
"""Host only validated original-video thread parts on the authorized media host."""
import argparse
import concurrent.futures
import fcntl
import json
from pathlib import Path
import subprocess
import urllib.parse
from prepare_bluesky_thread import sha
from release_originals import api,atomic,RES,REPO,TAG,now

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seq',required=True,type=int);a=p.parse_args()
    path=RES/'social/bluesky-threads'/f'{a.seq:03d}'/'manifest.json';data=json.loads(path.read_text())
    lock=(path.parent/'hosting.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if not data['caption_preserved_exactly'] or not data['packet_streams']:raise ValueError('Missing complete coverage validation')
    asset=json.loads((RES/'var/original-release.json').read_text())['assets'][f'{a.seq:03d}']
    if asset['sha256']!=data['source_sha256'] or asset['state']!='PUBLIC_MEDIA_VERIFIED':raise ValueError('Source no longer verified')
    rel=api(f'repos/{REPO}/releases/tags/{TAG}')
    remote={x['name']:x for page in api(f'repos/{REPO}/releases/{rel["id"]}/assets?per_page=100','--paginate','--slurp') for x in page}
    def upload(row):
        p=Path(row['path'])
        if sha(p)!=row['sha256'] or p.stat().st_size!=row['bytes']:raise ValueError('Thread part changed')
        subprocess.run(['nice','-n','15','ffmpeg','-v','error','-nostdin','-i',str(p),'-f','null','-'],check=True,capture_output=True)
        name=f'original-{a.seq:03d}-bsky-part-{row["part"]:02d}-{row["sha256"]}.mp4';r=remote.get(name)
        if r is None:r=api(f'https://uploads.github.com/repos/{REPO}/releases/{rel["id"]}/assets?name={urllib.parse.quote(name)}','--method','POST','-H','Content-Type: video/mp4','--input',str(p),timeout=900)
        if r['state']!='uploaded' or r['size']!=row['bytes'] or r.get('digest')!='sha256:'+row['sha256']:raise ValueError('Remote segment digest differs')
        return dict(row,url=r['browser_download_url'],asset_id=r['id'],remote_digest=r['digest'],verified_at=now())
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(upload,row):row['part'] for row in data['parts']}
        for f in concurrent.futures.as_completed(futures):
            row=f.result();data['parts']=[row if x['part']==row['part'] else x for x in data['parts']];atomic(path,data);print(json.dumps({'part':row['part'],'state':'PUBLIC_MEDIA_VERIFIED','asset_id':row['asset_id']}),flush=True)
    data['state']='ALL_THREAD_MEDIA_PUBLIC_VERIFIED';atomic(path,data)

if __name__=='__main__':main()
