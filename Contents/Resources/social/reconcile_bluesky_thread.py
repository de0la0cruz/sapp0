#!/usr/bin/env python3
"""Record whole-thread and partial publication evidence without creating posts."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse
from metricool_ops import R,atomic,upsert

def reconcile(seq,response):
    d=R/'social/bluesky-threads'/f'{seq:03d}';manifest=json.loads((d/'manifest.json').read_text());verified=json.loads((d/'draft-verification.json').read_text())
    result=json.loads(response.read_text())
    if result.get('isError'):raise ValueError('Provider returned an error; retain existing state for reconciliation')
    data=json.loads('\n'.join(x['text'] for x in result.get('content',[]) if x.get('type')=='text')).get('data',[])
    if isinstance(data,dict):data=[data]
    root=next((x for x in data if x.get('uuid')==verified['uuid']),None)
    if root is None:return {'state':'NOT_OBSERVED','policy':'Absence never authorizes retry.'}
    items=[root]+root.get('descendants',[])
    if len(items)!=len(manifest['parts']):raise ValueError('Incomplete thread observation; no ledger change')
    parts=[]
    for i,(item,original) in enumerate(zip(items,manifest['parts'])):
        if item['text']!=original['text']:raise ValueError('Thread text changed')
        if i and item.get('parentId')!=items[i-1]['id']:raise ValueError('Thread parent chain changed')
        provider=next(x for x in item['providers'] if x['network']=='bluesky');url=provider.get('publicUrl');parsed=urlparse(url or '')
        valid=parsed.scheme=='https' and parsed.netloc=='bsky.app' and '/profile/' in parsed.path and '/post/' in parsed.path
        parts.append({'part':i+1,'id':item['id'],'parent_id':item.get('parentId'),'provider_state':provider.get('status'),'detail':provider.get('detailedStatus'),'url':url if valid else None,'verified_published':provider.get('status')=='PUBLISHED' and valid,'draft':item.get('draft',False)})
    live=sum(x['verified_published'] for x in parts);failed=[x for x in parts if x['provider_state']=='ERROR']
    state='LIVE' if live==len(parts) else 'PARTIALLY PUBLISHED' if live else 'PUBLICATION FAILED' if failed else 'DRAFT VERIFIED' if any(x['draft'] for x in parts) else 'PUBLISHING' if any(x['provider_state']=='PUBLISHING' for x in parts) else 'SCHEDULED'
    receipt={'seq':seq,'edition':'video','platform':'Bluesky','account':'edgarinthemoment.bsky.social','state':state,'url':parts[0]['url'],'metricool_id':root['id'],'metricool_uuid':root['uuid'],'planner_url':f'https://app.metricool.com/planner/calendar?blogId=7769084&openWithPostUuid={root["uuid"]}','scheduled_at':root['publicationDate'],'parts':parts,'published_parts':live,'expected_parts':len(parts),'last_observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'last_observation_ref':str(response),'verification':'Whole original is LIVE only when every consecutive attached-video part has a provider PUBLISHED status and canonical permalink. Partial outcomes require individual reconciliation; never recreate the whole thread.'}
    prior_path=d/'thread-receipt.json'
    prior=json.loads(prior_path.read_text()) if prior_path.exists() else {}
    if prior.get('state')=='LIVE' and prior.get('public_verification_ref'):
        proof_path=d/'public-thread-verification.json';raw=proof_path.read_bytes();proof=json.loads(raw)
        if str(proof_path)!=prior['public_verification_ref'] or hashlib.sha256(raw).hexdigest()!=prior.get('public_verification_sha256') or proof.get('metricool_uuid')!=root['uuid'] or proof.get('state')!='PUBLIC_COMPLETE_VIDEO_THREAD_VERIFIED':raise ValueError('Public verification evidence changed')
        if len(proof['parts'])!=len(parts):raise ValueError('Public verification has incomplete coverage')
        for item,public,original in zip(parts,proof['parts'],manifest['parts']):
            if public['source_sha256']!=original['sha256'] or not public['verified_published']:raise ValueError('Public verification source changed')
            if item['url'] and item['url']!=public['url']:raise ValueError('Provider/public destination mismatch')
            item.update(provider_verified_published=item['verified_published'],verified_published=True,url=public['url'],public_video_cid=public['video_cid'])
        receipt.update(state='LIVE',published_parts=len(parts),url=parts[0]['url'],public_verification_ref=str(proof_path),public_verification_sha256=prior['public_verification_sha256'],last_public_observed_at=prior['last_public_observed_at'],verification=prior['verification'])
    atomic(prior_path,receipt);upsert(receipt);return receipt

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seq',type=int,required=True);p.add_argument('--response',type=Path,required=True);a=p.parse_args();print(json.dumps(reconcile(a.seq,a.response),ensure_ascii=False))
