"""Export only approved podcast media to the owner's existing podcast host."""
import argparse
import base64
import datetime
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
import shutil
import tempfile
import uuid
import xml.etree.ElementTree as XML
from email.utils import format_datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from archive import digest
from catalog import snapshot, load
REPO='de0la0cruz/apple-feeds'
TAG='sapp0-333-french-volume-01'
SITE='https://de0la0cruz.github.io/apple-feeds/sapp0'
ITUNES='http://www.itunes.com/dtds/podcast-1.0.dtd'
XML.register_namespace('itunes',ITUNES)
VOICE={'female':'voix féminine','male':'voix masculine'}
STAMP=ROOT/'var/feed-receipt.json'

def gh(*args,body=None):
    r=subprocess.run([shutil.which('gh') or '/opt/homebrew/bin/gh',*args],input=json.dumps(body).encode() if body is not None else None,capture_output=True)
    if r.returncode:raise RuntimeError(r.stderr.decode()[-1500:])
    return r.stdout.decode()

def api(path,body=None,method=None):
    args=['api','repos/'+REPO+'/'+path]
    if body is not None:args+=['--method',method or 'POST','--input','-']
    return json.loads(gh(*args,body=body))

def release():
    rels=json.loads(gh('release','list','--repo',REPO,'--limit','100','--json','tagName,name'))
    if not any(r['tagName']==TAG for r in rels):
        gh('release','create',TAG,'--repo',REPO,'--draft','--title','Sapp0 · 333 Rhizomes · éditions françaises','--notes','Éditions audio du podcast Sapp0. Les crédits de chaque épisode figurent dans les flux et les fichiers audio.')
    return json.loads(gh('release','view',TAG,'--repo',REPO,'--json','assets,isDraft,name'))

def add(node,name,value):
    XML.SubElement(node,name).text=str(value)

def feed(voice,items,owner_email=None):
    title='333 Rhizomes · '+VOICE[voice]
    c=XML.Element('rss',{'version':'2.0'});channel=XML.SubElement(c,'channel')
    for k,v in {'title':title,'link':SITE+'/', 'description':'Trois cent trente-trois essais philosophiques sur les arts, la mémoire et l’athéologie. Édition en français avec narration de synthèse.', 'language':'fr-FR','{'+ITUNES+'}author':'Edgar de la Cruz','{'+ITUNES+'}explicit':'true','{'+ITUNES+'}type':'episodic'}.items():add(channel,k,v)
    XML.SubElement(channel,'{'+ITUNES+'}category',{'text':'Society & Culture'}).append(XML.Element('{'+ITUNES+'}category',{'text':'Philosophy'}))
    XML.SubElement(channel,'{'+ITUNES+'}image',{'href':SITE+'/'+voice+'.jpg'})
    if owner_email:
        owner=XML.SubElement(channel,'{'+ITUNES+'}owner')
        add(owner,'{'+ITUNES+'}name','Edgar de la Cruz')
        add(owner,'{'+ITUNES+'}email',owner_email)
    for script,receipt,asset in reversed(items):
        node=XML.SubElement(channel,'item');add(node,'title',receipt['title'])
        add(node,'description',script['title']+' · '+script['artist']+'. '+script['voice_credit']+' https://github.com/marytts/upmc-jessica-data · https://github.com/marytts/upmc-pierre-data · https://creativecommons.org/licenses/by-sa/4.0/ . '+script['credit']+' '+script['disclaimer'])
        date=datetime.datetime.fromisoformat(receipt['verified_at']);add(node,'pubDate',format_datetime(date))
        XML.SubElement(node,'guid',{'isPermaLink':'false'}).text=str(uuid.uuid5(uuid.NAMESPACE_URL,SITE+'/'+voice+'/'+str(script['seq'])))
        XML.SubElement(node,'enclosure',{'url':asset,'length':str(receipt['bytes']),'type':'audio/mpeg'})
        add(node,'{'+ITUNES+'}duration',round(receipt['duration_seconds']));add(node,'{'+ITUNES+'}explicit','true')
    return XML.tostring(c,encoding='utf-8',xml_declaration=True)

def deploy(files):
    head=api('git/ref/heads/gh-pages')['object']['sha']; tree=api('git/commits/'+head)['tree']['sha']
    # New Git tree builds on the existing gh-pages tree and changes only this show's folder.
    entries=[]
    for path,data in files.items():
        obj=api('git/blobs',{'content':base64.b64encode(data).decode(),'encoding':'base64'})
        entries.append(dict(path='sapp0/'+path,mode='100644',type='blob',sha=obj['sha']))
    new=api('git/trees',{'base_tree':tree,'tree':entries})['sha']
    if new==tree:return head
    sha=api('git/commits',dict(message='Publish reviewed Sapp0 French podcast editions',tree=new,parents=[head]))['sha']
    api('git/refs/heads/gh-pages',dict(sha=sha,force=False),'PATCH')
    return sha

def publish():
    rel=release();assets={r['name']:r for r in rel['assets']}
    shows={v:[] for v in VOICE}; public=[]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=3) as uploader:
        uploads=[]
        for p in sorted((ROOT/'podcasts/episodes').glob('*/script.json')):
            s=json.loads(p.read_text())
            if s['mode']!='canonical French' and s.get('publication_ready') is not True:continue
            both=[]
            for v in VOICE:
                receipt=p.parent/(v+'.json');f=p.parent/(v+'.mp3')
                if not receipt.exists() or not f.exists():break
                r=json.loads(receipt.read_text())
                if r.get('sequence')!=s['seq'] or r.get('edition')!=v or r.get('bytes')!=f.stat().st_size or digest(p.parent/'french.txt')!=s['text_sha256'] or not r['full_decode_verified'] or r['text_sha256']!=s['text_sha256'] or r['sha256']!=digest(f):break
                both.append((v,r,f))
            if len(both)!=2:continue
            row=dict(seq=s['seq'],name=s['artist'],title=s['title'])
            for v,r,f in both:
                name=f"{int(s['seq']):03d}-{v}-{r['sha256'][:12]}.mp3"
                if name not in assets:
                    dest=Path(tmp)/name;os.link(f,dest)
                    uploads.append(uploader.submit(gh,'release','upload',TAG,str(dest),'--repo',REPO))
                else:
                    expected=assets[name].get('digest')
                    if expected!='sha256:'+r['sha256']:raise ValueError('Remote checksum mismatch: '+name)
                url=f'https://github.com/{REPO}/releases/download/{TAG}/{name}'
                shows[v].append((s,r,url));row[v]=url
            public.append(row)
        for outstanding in uploads:outstanding.result()
    if not public:raise ValueError('No complete approved pairs')
    if STAMP.is_file():
        previous=json.loads(STAMP.read_text())
        missing={x['seq'] for x in previous['feed_episodes']}-{x['seq'] for x in public}
        if missing:raise ValueError('Keeping the previous feed while locally missing releases are reconciled: '+str(sorted(missing)))
    if rel['isDraft']:gh('release','edit',TAG,'--repo',REPO,'--draft=false')
    # Check every release object independently before exposing feed enclosures.
    remote=json.loads(gh('release','view',TAG,'--repo',REPO,'--json','assets'))['assets']
    hashes={a['name']:a.get('digest') for a in remote}
    for items in shows.values():
        for s,r,url in items:
            if hashes.get(url.rsplit('/',1)[1])!='sha256:'+r['sha256']:raise ValueError('Asset verification failed: '+url)
    summary=snapshot()
    data={'total':summary['total'],'videos':summary['counts']['videos'],'posts':summary['counts']['live'],'episodes':public}
    originals=load(ROOT/'var/original-release.json',{}).get('assets',{})
    indexed={e['seq']:e for e in summary['episodes']}
    data['originals']=[]
    for key,row in sorted(originals.items()):
        seq=int(key); current=indexed.get(seq)
        if not current or not current['video'] or row.get('state')!='PUBLIC_MEDIA_VERIFIED':continue
        url=row.get('url','')
        if not url.startswith('https://github.com/'+REPO+'/releases/download/') or not url.endswith('.mp4'):continue
        data['originals'].append(dict(seq=seq,name=current['name'],url=url))
    owner_email=load(ROOT/'var/public-feed-contact.json',{}).get('approved_public_email')
    files={v+'.xml':feed(v,items,owner_email) for v,items in shows.items()}
    for v in VOICE:files[v+'.jpg']=(ROOT/'distribution'/(v+'.jpg')).read_bytes()
    files['index.html']=(ROOT/'distribution/public.html').read_bytes();files['catalog.json']=json.dumps(data,ensure_ascii=False).encode()
    commit=deploy(files)
    receipt={'site':SITE+'/','commit':commit,'feed_pairs':len(public),'originals_signature':hashlib.sha256(json.dumps(data['originals'],sort_keys=True).encode()).hexdigest(),'originals_public':len(data['originals']),'feed_episodes':public,'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    receipt['public_email_fingerprint']=hashlib.sha256((owner_email or '').encode()).hexdigest()
    temp=STAMP.with_suffix('.tmp');temp.write_text(json.dumps(receipt,ensure_ascii=False));os.replace(temp,STAMP)
    print('Feed deployment',commit,len(public),'pairs',flush=True)
if __name__=='__main__':
    import fcntl
    with (ROOT/'var/feed.lock').open('a') as owner:
        try:fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:sys.exit(0)
        publish()
