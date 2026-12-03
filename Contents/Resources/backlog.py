"""Verify and import the existing Anima publication backlog without changing its originals."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile
from archive import LIB, copy, digest
from catalog import FILES
from manage import atomic

def ingest():
    source=Path.home()/'Desktop/Anima Renaissance - publication en attente'
    manifest=source/'ANIMA_PENDING_POSTS.json'
    data=json.loads(manifest.read_text())
    corpus=LIB/'Anima Renaissance'
    copy(manifest,corpus/manifest.name)
    rows=[]
    for key,zipname,folder in [('feed_video','RENAISSANCE_50_VIDEOS.zip','videos'),('story_video','RENAISSANCE_50_STORIES.zip','stories')]:
        with ZipFile(source/zipname) as archive:
            for item in data['items']:
                media=item[key];name=media['filename']
                if Path(name).name!=name:raise ValueError(name)
                target=corpus/folder/name;target.parent.mkdir(exist_ok=True)
                if not target.exists():
                    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                        temp=Path(tmp)/'video'
                        with archive.open(folder+'/'+name) as inp,temp.open('wb') as out:shutil.copyfileobj(inp,out)
                        if digest(temp)!=media['sha256'] or temp.stat().st_size!=media['bytes']:raise ValueError(name)
                        temp.rename(target)
                if digest(target)!=media['sha256']:raise ValueError(name)
                rows.append(dict(id=item['id'],title=item['subject_for_internal_tracking'],edition=folder,file=name,bytes=media['bytes'],sha256=media['sha256'],caption=item['caption']))
    out={'collection':'Anima Renaissance','items':rows,'placements':data['total_requested_placements'],'historical_verified_posts':data['new_live_posts_verified'],'sequence':'after the 333'}
    atomic(FILES/'backlog.json',out)
    print(len(rows),'backlog files match their archived SHA-256',flush=True)
if __name__=='__main__':ingest()
