"""Check both publicly served RSS documents against the local release receipt."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from publish import ROOT, SITE, ITUNES

def check(voice, receipt, complete):
    url=SITE+'/'+voice+'.xml'
    request=urllib.request.Request(url+'?revision='+receipt['commit'],headers={'Cache-Control':'no-cache','User-Agent':'Sapp0 RSS verifier'})
    with urllib.request.urlopen(request,timeout=35) as response:
        data=response.read()
    channel=ET.fromstring(data).find('channel')
    episodes=receipt['feed_episodes']
    if complete and len(episodes)!=333:raise ValueError('The current release has fewer than 333 pairs.')
    contact=ROOT/'var/public-feed-contact.json'
    if contact.is_file():
        address=json.loads(contact.read_text())['approved_public_email']
        if channel.findtext('{'+ITUNES+'}owner/{'+ITUNES+'}email')!=address:
            raise ValueError('Public feed owner contact differs from the approved address.')
    remote={item.findtext('guid'):item for item in channel.findall('item')}
    if len(remote)!=len(channel.findall('item')) or len(remote)!=len(episodes):
        raise ValueError('Public GUIDs differ in count from the commit snapshot.')
    for row in episodes:
        n=row['seq']; guid=str(uuid.uuid5(uuid.NAMESPACE_URL,SITE+'/'+voice+'/'+str(n)))
        local=json.loads((ROOT/'podcasts/episodes'/f'{n:03d}'/(voice+'.json')).read_text())
        item=remote[guid];enclosure=item.find('enclosure')
        if (enclosure.get('url'),int(enclosure.get('length')),enclosure.get('type'))!=(row[voice],local['bytes'],'audio/mpeg'):
            raise ValueError('Public enclosure difference at '+str(n))
        if item.findtext('title')!=local['title'] or int(item.findtext('{'+ITUNES+'}duration'))!=round(local['duration_seconds']):
            raise ValueError('Public title or duration difference at '+str(n))
    playback=[]
    for row in [episodes[0],episodes[len(episodes)//2],episodes[-1]]:
        with urllib.request.urlopen(urllib.request.Request(row[voice],headers={'Range':'bytes=0-127'}),timeout=30) as response:
            sample=response.read(128)
            if response.status!=206 or len(sample)!=128 or not response.headers.get('Content-Range','').startswith('bytes 0-127/'):
                raise ValueError('The public media host did not return the requested audio range.')
            playback.append({'seq':row['seq'],'url':row[voice],'range':response.headers['Content-Range']})
    return {'feed':url,'episodes':len(episodes),'xml_sha256':hashlib.sha256(data).hexdigest(),'playback_checks':playback}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--complete',action='store_true');args=parser.parse_args()
    receipt=json.loads((ROOT/'var/feed-receipt.json').read_text())
    with ThreadPoolExecutor(2) as workers:
        reports=list(workers.map(lambda v:check(v,receipt,args.complete),['female','male']))
    result={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'commit':receipt['commit'],'pairs':receipt['feed_pairs'],'feeds':reports}
    dest=ROOT/'var/public-rss-audit.json';temp=dest.with_suffix('.tmp');temp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');os.replace(temp,dest)
    print('Verified both public RSS feeds at',receipt['feed_pairs'],'episodes each.')
if __name__=='__main__':main()
