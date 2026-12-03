#!/usr/bin/env python3
"""Build guarded Metricool requests and record official connector responses."""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import re
from urllib.parse import urlparse,parse_qs
from zoneinfo import ZoneInfo

R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R))
import catalog
D=R/'social/metricool'
NAMES={'instagram':'Instagram · Edgar','youtube':'YouTube'}
ACCOUNTS={'instagram':'edgar.dela.cruz','youtube':'UCu8m4hZOpTtpmazTa3WffRg'}


def canonical_url(network,url):
    if not isinstance(url,str):return False
    parsed=urlparse(url)
    if parsed.scheme!='https':return False
    if network=='instagram':return parsed.netloc in ('instagram.com','www.instagram.com') and bool(re.fullmatch(r'/(?:p|reel)/[A-Za-z0-9_-]+/?',parsed.path))
    if network=='youtube':
        if parsed.netloc=='youtu.be':return bool(re.fullmatch(r'/[A-Za-z0-9_-]{11}',parsed.path))
        return parsed.netloc in ('youtube.com','www.youtube.com') and parsed.path=='/watch' and bool(re.fullmatch(r'[A-Za-z0-9_-]{11}',parse_qs(parsed.query).get('v',[''])[0]))
    return False


def atomic(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,t=tempfile.mkstemp(dir=p.parent,prefix='.saving-')
    try:
        with os.fdopen(fd,'w') as f:json.dump(d,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(t,p)
    finally:
        if os.path.exists(t):os.unlink(t)


def upsert(row):
    with (R/'var/distribution.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        p=R/'var/distribution.json';rows=json.loads(p.read_text()) if p.exists() else []
        key=lambda x:(x['seq'],x['edition'],x['platform'])
        old=next((x for x in rows if key(x)==key(row)),None)
        if old and old['state']=='LIVE' and row['state']!='LIVE':raise ValueError('Refusing to downgrade verified live receipt')
        atomic(p,[x for x in rows if key(x)!=key(row)]+[row])


def media_transport_hold(seq):
    path=D/f'{seq:03d}-media-transport-hold.json'
    hold=json.loads(path.read_text()) if path.exists() else {}
    return hold if hold.get('state')=='HOLD' else None


def global_submission_hold(target=None):
    path=D/'global-submission-hold.json'
    hold=json.loads(path.read_text()) if path.exists() else {}
    if hold.get('mode')=='MONTHLY_ENTITLEMENT':
        from metricool_capacity import assess
        assessed=assess(R,target=target)
        return assessed if assessed['state']=='HOLD' else None
    return hold if hold.get('state')=='HOLD' else None


def prepare(seq,network):
    name=NAMES[network];request=D/f'{seq:03d}-{network}-request.json'
    if request.exists():raise ValueError('Existing attempt/receipt must be reconciled, not repeated')
    if global_submission_hold():raise ValueError('Global submission hold: reconcile the observed account capacity before new placements')
    if media_transport_hold(seq):raise ValueError('Media transport hold requires reconciliation before another destination submission')
    base=catalog.posts_by_episode().get((seq,name),{})
    if seq==1 and network=='instagram' and base.get('state')=='APPROVAL':
        reconciliation=D/'001-instagram-route-reconciliation.json'
        if reconciliation.exists():
            cleared=json.loads(reconciliation.read_text());old=Path(cleared['old_receipt']['path']);raw=old.read_bytes();evidence=json.loads(raw)
            if cleared.get('new_route_may_prepare') and hashlib.sha256(raw).hexdigest()==cleared['old_receipt']['sha256'] and evidence.get('upload_started') is False and evidence.get('post_clicked') is False:
                base={}  # No previous media submission; independently authorized connector route.
    if base.get('state') in ('LIVE','SUBMITTED','APPROVAL','LIMIT—Y','LIMIT—B'):
        raise ValueError('Prior publication/draft/account state requires reconciliation: '+base['state'])
    rows=json.loads((R/'var/distribution.json').read_text())
    current=next((x for x in rows if x['seq']==seq and x['edition']=='video' and x['platform']==name),{})
    if current.get('state') in ('LIVE','SCHEDULED','ATTEMPTED','SUBMITTED'):
        raise ValueError('Operational receipt already exists')
    assets=json.loads((R/'var/original-release.json').read_text())['assets'];asset=assets[f'{seq:03d}']
    if asset['state']!='PUBLIC_MEDIA_VERIFIED':raise ValueError('Public video not digest verified')
    packets=[p for root in (catalog.ARCHIVE,catalog.SOURCE) for p in (root/'POSTING').glob(f'{seq:03d}_CAPTION_PACKET.v*.json')]
    packet_path=max(packets,key=catalog.version);raw=packet_path.read_bytes();packet=json.loads(raw)
    side=packet_path.with_suffix(packet_path.suffix+'.sha256')
    if side.exists() and side.read_text().split()[0]!=hashlib.sha256(raw).hexdigest():raise ValueError('Caption packet hash mismatch')
    if packet['video_ref']['sha256']!=asset['sha256']:raise ValueError('Caption packet refers to another video')
    if len(packet['caption'])>(2200 if network=='instagram' else 5000):raise ValueError('Prepared caption exceeds route limit')
    if network=='youtube' and (not isinstance(packet.get('made_for_kids'),bool) or not packet.get('youtube_title')):raise ValueError('Missing frozen YouTube title/audience')
    if network=='youtube' and len(packet['youtube_title'])>100:raise ValueError('Frozen YouTube title exceeds 100 characters')
    tz=ZoneInfo('America/Detroit');when=(dt.datetime.now(tz)+dt.timedelta(minutes=10)).replace(microsecond=0)
    spacing=dt.timedelta(minutes=32 if network=='instagram' else 150)
    for old in D.glob(f'*-{network}-request.json'):
        x=json.loads(old.read_text())
        if x.get('receipt'):when=max(when,dt.datetime.fromisoformat(x['payload']['date'])+spacing)
    if global_submission_hold(target=when):raise ValueError('Global submission hold: target month requires available observed entitlement')
    info={'providers':[{'network':network}],'publicationDate':{'dateTime':when.strftime('%Y-%m-%dT%H:%M:%S'),'timezone':'America/Detroit'},'text':packet['caption'],'media':[asset['url']],'autoPublish':True,'draft':False,'shortener':False}
    if network=='instagram':info['instagramData']={'type':'REEL','showReelOnFeed':True,'isAiGenerated':True}
    else:info['youtubeData']={'title':packet['youtube_title'],'type':'video','privacy':'public','tags':[],'madeForKids':packet['made_for_kids'],'isAiGeneratedContent':True}
    payload={'blogId':'7769084','date':when.isoformat(),'info':json.dumps(info,ensure_ascii=False)}
    record={'seq':seq,'platform':name,'network':network,'state':'ATTEMPTED','account':ACCOUNTS[network],'attempt_marked_at':dt.datetime.now(dt.timezone.utc).isoformat(),'asset_sha256':asset['sha256'],'caption_packet_sha256':hashlib.sha256(raw).hexdigest(),'payload':payload}
    atomic(request,record)
    upsert({'seq':seq,'edition':'video','platform':name,'state':'ATTEMPTED','url':None,'request_ref':str(request),'reason':'Reconcile this attempt before any retry.'})
    return payload


def receipt(seq,network,response):
    path=D/f'{seq:03d}-{network}-request.json';request=json.loads(path.read_text())
    result=json.loads(Path(response).read_text());texts=[c['text'] for c in result.get('content',[]) if c.get('type')=='text']
    raw='\n'.join(texts)
    try:parsed=json.loads(raw)
    except ValueError:parsed={}
    data=parsed.get('data',{})
    row={'seq':seq,'edition':'video','platform':NAMES[network],'url':None,'account':ACCOUNTS[network],'response_ref':str(response)}
    if not result.get('isError') and data.get('id') and any(p['network']==network for p in data.get('providers',[])) and not data.get('draft'):
        row.update(state='SCHEDULED',metricool_id=data['id'],metricool_uuid=data.get('uuid'),planner_url=data.get('plannerUrl'),scheduled_at=data.get('publicationDate'),provider_status=data['providers'],verification='Official Metricool response; publication still unverified.')
    else:
        row.update(state='SUBMISSION NEEDS RECONCILIATION',reason=raw[:2000])
        if any(x in raw.lower() for x in ['limit','quota','plan','upgrade']):row['state']='BLOCKED · PROVIDER LIMIT'
    upsert(row)  # Validate LIVE preservation before replacing the request record.
    request.update(state=row['state'],receipt=row);atomic(path,request)
    return row


def reconcile(response):
    result=json.loads(Path(response).read_text());raw='\n'.join(c['text'] for c in result.get('content',[]) if c.get('type')=='text')
    data=json.loads(raw).get('data',[]);changed=[]
    for path in D.glob('*-request.json'):
        request=json.loads(path.read_text());old=request.get('receipt',{})
        post=next((p for p in data if p.get('id')==old.get('metricool_id') or p.get('uuid')==old.get('metricool_uuid')),None)
        if post is None:continue  # Absence never implies success or authorizes retry.
        network=path.name.split('-')[1];provider=next((p for p in post.get('providers',[]) if p.get('network')==network),None)
        if provider is None:continue
        state=provider.get('status','UNKNOWN');row=dict(old,provider_status=post['providers'],last_observed_at=dt.datetime.now(dt.timezone.utc).isoformat(),last_observation_ref=str(response))
        if state=='PENDING':row['state']='SCHEDULED'
        elif state=='PUBLISHING':row['state']='PUBLISHING'
        elif state in ('ERROR','FAILED'):row.update(state='PUBLICATION FAILED',reason=provider.get('detailedStatus','Provider reported failure'))
        elif state in ('PUBLISHED','SENT'):
            url=provider.get('publicUrl') or provider.get('postUrl') or provider.get('url')
            if canonical_url(network,url):row.update(state='LIVE',url=url,verification='Official Metricool provider published status with canonical destination URL.')
            else:row.update(state='PUBLISHED · LINK PENDING',url=None)
        else:row.update(state='RECONCILIATION REQUIRED',reason=str(provider))
        if old.get('state')=='LIVE' and row['state']!='LIVE':
            row=dict(old,latest_provider_observation={
                'providers':post['providers'],'observed_at':row['last_observed_at'],
                'response_ref':str(response),'requires_review':state in ('ERROR','FAILED','UNKNOWN'),
                'note':'Prior verified publication receipt retained; this observation does not replace its canonical link or evidence.'})
        upsert(row)
        request.update(state=row['state'],receipt=row);atomic(path,request);changed.append(row)
    return changed


def candidates():
    if global_submission_hold():return []
    assets=json.loads((R/'var/original-release.json').read_text()).get('assets',{})
    source=catalog.posts_by_episode();result=[]
    for key,asset in sorted(assets.items()):
        if asset.get('state')!='PUBLIC_MEDIA_VERIFIED':continue
        seq=int(key)
        if media_transport_hold(seq):continue
        for network,name in NAMES.items():
            if (D/f'{seq:03d}-{network}-request.json').exists():continue
            if source.get((seq,name),{}).get('state') in ('LIVE','SUBMITTED','APPROVAL','LIMIT—Y','LIMIT—B'):continue
            packets=[p for root in (catalog.ARCHIVE,catalog.SOURCE) for p in (root/'POSTING').glob(f'{seq:03d}_CAPTION_PACKET.v*.json')]
            if not packets:continue
            packet=json.loads(max(packets,key=catalog.version).read_text())
            if packet.get('video_ref',{}).get('sha256')==asset['sha256']:result.append({'seq':seq,'network':network})
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['prepare','receipt','reconcile','candidates']);p.add_argument('--seq',type=int);p.add_argument('--network',choices=list(NAMES));p.add_argument('--response',type=Path)
    a=p.parse_args();D.mkdir(parents=True,exist_ok=True)
    if a.action in ('receipt','reconcile') and not a.response:p.error('--response required')
    if a.action not in ('reconcile','candidates') and (a.seq is None or a.network is None):p.error('--seq and --network required')
    data=candidates() if a.action=='candidates' else reconcile(a.response) if a.action=='reconcile' else prepare(a.seq,a.network) if a.action=='prepare' else receipt(a.seq,a.network,a.response)
    print(json.dumps(data,ensure_ascii=False))


if __name__=='__main__':main()
