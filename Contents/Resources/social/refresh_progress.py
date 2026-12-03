#!/usr/bin/env python3
"""Derive original social progress from durable local receipts; never publish."""
import collections
import datetime
import json
import sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R));import catalog
from metricool_ops import atomic, global_submission_hold
from metricool_capacity import assess

def main():
    release=catalog.load(R/'var/original-release.json',{})
    rows=catalog.load(R/'var/distribution.json',[]);operational=[x for x in rows if x.get('edition')=='video']
    canonical=catalog.table('VIDEOS');source=catalog.posts_by_episode();merged=dict(source)
    for row in operational:merged[row['seq'],row['platform']]=row
    destinations={}
    for name in catalog.SOCIAL:
        counts=collections.Counter(merged.get((seq,name),{}).get('state','READY') for seq in canonical)
        destinations[name]={'canonical_states':dict(counts),'new_receipt_states':dict(collections.Counter(x['state'] for x in operational if x['platform']==name)),'live':[{'seq':s,'url':r['url']} for (s,n),r in sorted(merged.items()) if n==name and r.get('state')=='LIVE' and r.get('url')]}
    result={'schema':'sapp0-original-social-progress-v1','captured_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'canonical_verified_originals':len(canonical),'public_originals':len(release.get('by_seq',{})),'hosting_remaining':len(set(canonical)-{int(x) for x in release.get('by_seq',{})}),'new_operational_counts':dict(collections.Counter(x['state'] for x in operational)),'destinations':destinations,'worker':catalog.load(R/'var/original-host-worker.json',{}),'route_status':catalog.load(R/'var/original-route-status.json',{}),'cadence':{'Instagram · Edgar':'32 minutes between submitted slots; conservative <=50 per rolling day','YouTube':'150 minutes between submitted slots; conservative <=10 per rolling day'},'limitations':{'Facebook':'Connected Metricool account differs from authorized AntiGod NotGod destination and is untouched. Native route confirmations and exact permalink receipts are tracked separately.','Instagram · Pure':'Exact pure_atheologist account absent from Metricool; native route confirmations and exact permalink receipts are tracked separately.','X':'Exact @pornotheologist route requires coordinated native browser access; uncertain prior submissions are never automatically retried.','Bluesky':'Complete copy-codec threads preserve the full original and caption within route limits. See route_status for the publicly verified five-video pilot and current first-party media-transport capability. Further bulk activation awaits a scalable typed-media route; whole episodes require verified public video replies for every part.'},'scope':'Host worker uploads only verified originals and never publishes to social networks. Social creates use the official Metricool connector or coordinated native UI with per-route durable attempt guards. Scheduled and submitted are not LIVE.'}
    hold=global_submission_hold()
    result['new_connector_submission_hold']=hold
    result['monthly_capacity']=assess(R)
    atomic(R/'var/metricool-capacity.json',result['monthly_capacity'])
    if hold:result['limitations']['Metricool']=hold['reason']
    atomic(R/'var/original-social-progress.json',result)
    print(json.dumps({k:result[k] for k in ('captured_at','canonical_verified_originals','public_originals','hosting_remaining','new_operational_counts')}))

if __name__=='__main__':main()
