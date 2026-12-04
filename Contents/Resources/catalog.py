import csv
import json
import re
from collections import Counter
from functools import lru_cache
import sqlite3
import sys
from pathlib import Path
from archive import ARCHIVE, SOURCE, HERE, PROJECT, LIB, latest, version, digest

SOCIAL = ("Facebook", "Instagram · Edgar", "Instagram · Pure", "X", "Bluesky", "YouTube")
POD_SERVICES = ("YouTube Podcasts","Spotify","Apple Podcasts")
FILES = HERE / "var"

def load(path, fallback=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):
        return fallback

def latest_data(folder, pattern):
    options=[p for root in (ARCHIVE,SOURCE) for p in (root/folder).glob(pattern)]
    return max(options,key=version) if options else None

def table(folder):
    index=latest_data(folder,"INDEX.v*.tsv")
    if not index:return {}
    with index.open(encoding="utf8") as f:
        return {int(r["seq"]):r for r in csv.DictReader(f,delimiter="\t")}

def media(folder,filename):
    if not filename or Path(filename).name!=filename:return None
    return next((p for p in (ARCHIVE/folder/filename,SOURCE/folder/filename) if p.is_file()),None)

def posts_by_episode():
    reports=[*LIB.glob("AGNG 333 - Videos Yet to Post - *.md"),*PROJECT.glob("AGNG 333 - Videos Yet to Post - *.md")]
    posts={}
    if reports:
        for line in max(reports,key=version).read_text().splitlines():
            cells=[s.strip() for s in line.strip("|").split("|")]
            if len(cells)!=10 or not re.fullmatch(r'\d{3}',cells[0]):continue
            seq=int(cells[0])
            for platform,cell in zip(SOCIAL,cells[4:]):
                link=re.fullmatch(r'\[LIVE\]\((https://[^\s]+)\)',cell)
                posts[seq,platform]={"platform":platform,"state":"LIVE" if link else cell,"url":link.group(1) if link else None}
    manifest=latest_data("POSTING","PUBLICATION_MANIFEST.v*.json")
    records=(load(manifest,{}) if manifest else {}).get("records",[])
    for row in records:
        p=row['platform']; platform={"facebook":"Facebook","x":"X","bluesky":"Bluesky","youtube":"YouTube","instagram":"Instagram · " + ("Edgar" if row.get('account')=='edgar.dela.cruz' else "Pure")}.get(p)
        if not platform:continue
        key=(int(row['seq']),platform)
        if row['status']=="LIVE_VERIFIED":posts[key]={"platform":platform,"state":"LIVE","url":row.get('verified_live_permalink')}
    return posts

@lru_cache(maxsize=3000)
def checked_hash(path, size, mtime, change, identity):
    return digest(path)

def file_hash(path):
    stat=path.stat()
    return checked_hash(path,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,stat.st_ino)

def narration_identity(seq, audio_row, historical_voice):
    """Project the indexed voice; expose a provider only from matching evidence."""
    result={'voice':audio_row.get('voice') or historical_voice,
            'historical_source_voice':historical_voice,'provider':None}
    audio=media('AUDIO',audio_row.get('file'))
    if not audio:return result
    receipt=audio.with_name(audio.stem+'.NARRATION.verification.v1.json')
    evidence=load(receipt,{})
    try:
        pin=evidence.get('audio_ref',{})
        if (evidence.get('schema')=='sapp0-provider-narration-verification-v1'
            and evidence.get('seq')==seq
            and evidence.get('source_correspondence_from_independent_review') is True
            and Path(pin['path']).name==audio.name and pin['bytes']==audio.stat().st_size
            and pin['sha256']==audio_row['sha256']==file_hash(audio)
            and all(evidence.get(k) for k in ('provider','route','voice_id','voice_name'))):
            result.update(provider=evidence['provider'],voice_id=evidence['voice_id'],
                          voice_name=evidence['voice_name'],narration_route=evidence['route'],
                          narration_evidence=str(receipt))
    except (OSError,KeyError,TypeError):pass
    return result

def edition(n, voice):
    home=HERE/'podcasts/episodes'/f'{n:03d}'
    script=load(home/'script.json',{})
    receipt=load(home/(voice+'.json'),{})
    audio=home/(voice+'.mp3')
    try:
        if (script.get('seq')==n and receipt.get('sequence')==n and receipt.get('edition')==voice
            and receipt.get('full_decode_verified') is True and audio.stat().st_size==receipt['bytes']
            and receipt['bytes']>0 and file_hash(audio)==receipt['sha256']
            and file_hash(home/'french.txt')==receipt['text_sha256']==script['text_sha256']):
            return audio
    except (KeyError,OSError):pass
    return None

def podcast_video(n,voice):
    folder=LIB/'French YouTube Podcasts'/f'{n:03d}'
    audio=load(HERE/'podcasts/episodes'/f'{n:03d}'/(voice+'.json'),{})
    hash_value=audio.get('sha256','')
    if not re.fullmatch('[0-9a-f]{64}',hash_value):return None
    base=voice+'-'+hash_value[:16]
    receipt=load(folder/(base+'.json'),{})
    if receipt.get('sequence')!=n or receipt.get('edition')!=voice or receipt.get('source_audio_sha256')!=hash_value or receipt.get('full_decode_verified') is not True:return None
    video=folder/(base+'.mp4')
    return video if video.is_file() and file_hash(video)==receipt.get('sha256') else None

def mirror_state():
    path=Path.home()/'Library/Mobile Documents/com~apple~CloudDocs/AGNG2/Sapp0 Studio/MIRROR-RECEIPT.json'
    receipt=load(path,{})
    cloud=receipt.get('cloud',{})
    return {'local':receipt.get('local_state','Awaiting local mirror'),'files':receipt.get('files',0),
            'checked':receipt.get('completed_at'),'cloud':cloud.get('state','unknown'),
            'statuses':cloud.get('flags',cloud.get('resource_status_counts',{})),
            'errors':cloud.get('error_counts',{})}

def ledger_counts():
    sys.path.insert(0,str(HERE/'governance'))
    from intake import default_data
    database=default_data()/'register.sqlite3'
    if not database.is_file():return {}
    with sqlite3.connect(database,timeout=2) as conn:
        total,confirmed=conn.execute('select count(*),count(receipt) from outbox').fetchone()
    return {'events':total,'confirmed':confirmed,'pending':total-confirmed}

def snapshot():
    essays,video,audio=(table(d) for d in ('ESSAYS','VIDEOS','AUDIO'))
    pubs=posts_by_episode(); jobs=[]; counts=Counter()
    edits=load(FILES/"distribution.json",[])
    for i,e in sorted(essays.items()):
        v=video.get(i,{})
        ready=bool(media('VIDEOS',v.get('file')))
        job={"seq":i,"name":e['artist'],"language":e['language'],"video":ready,"voice":e['chatgpt_voice'],"file":v.get("file"),"essay":e['file'],"audio":audio.get(i,{}).get('file'),"editions":{},"posts":[]}
        job.update(narration_identity(i,audio.get(i,{}),e['chatgpt_voice']))
        for gender in ('female','male'):
            job['editions'][gender]=bool(edition(i,gender))
            counts[gender]+=int(job['editions'][gender])
        job['podcastVideos']={voice:bool(podcast_video(i,voice)) for voice in ('female','male')}
        counts['podcastVideos']+=sum(job['podcastVideos'].values())
        for dest in SOCIAL:
            row=pubs.get((i,dest),{"platform":dest,"state":"READY" if ready else "GEN","url":None})
            if ready and row['state'] in ('GEN','CAPTION-DRAFT / HELD','CAPTION-PENDING','CAPTION-REVIEWED / GLOBAL-HOLD'):row=dict(row,state="READY")
            job['posts'].append(row)
        job['distribution']=[r for r in edits if r.get('seq')==i]
        for row in job['distribution']:
            if row.get('edition')=='video':
                for k,old in enumerate(job['posts']):
                    if old['platform']==row['platform']:job['posts'][k]=row
        counts['live']+=sum(x['state']=='LIVE' and bool(x['url']) for x in job['posts'])
        counts['videos']+=int(ready)
        jobs.append(job)
    return {"episodes":jobs,"total":len(jobs),"counts":dict(counts),"accounts":load(FILES/"accounts.json",[]),
            "limits":load(FILES/"limits.json",[]),"tasks":load(HERE/'governance/master_tasks.json',[]),
            "podcastWorker":{k:v for k,v in load(HERE/'podcasts/status.json',{}).items() if k in ("verified_pairs","active","running","updated","errors","scripts_ready")},
            "blockchain":ledger_counts(),"feed":{k:v for k,v in load(FILES/"feed-receipt.json",{}).items() if k!="feed_episodes"},"directoryStatus":load(FILES/"directories.json",[]),"mirror":mirror_state(),"library":str(ARCHIVE)}
