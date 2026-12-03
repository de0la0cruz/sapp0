#!/usr/bin/env python3
"""Create complete copy-codec Bluesky thread segments; never schedule or publish."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R));import catalog
from metricool_ops import atomic

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    return h.hexdigest()

def probe(p,packets=False):
    args=['ffprobe','-v','error','-of','json']
    args+=['-show_packets','-show_data_hash','sha256','-show_entries','packet=stream_index,data_hash'] if packets else ['-show_entries','format=duration,size:stream=index,codec_type,codec_name']
    return json.loads(subprocess.check_output(args+[str(p)]))

def packet_streams(paths):
    out={}
    for p in paths:
        for q in probe(p,True)['packets']:out.setdefault(str(q['stream_index']),[]).append(q['data_hash'])
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seq',type=int,required=True);a=p.parse_args();key=f'{a.seq:03d}'
    asset=json.loads((R/'var/original-release.json').read_text())['assets'][key]
    if asset['state']!='PUBLIC_MEDIA_VERIFIED':raise ValueError('Full original must be verified public first')
    packets=[p for root in (catalog.ARCHIVE,catalog.SOURCE) for p in (root/'POSTING').glob(f'{key}_CAPTION_PACKET.v*.json')]
    pp=max(packets,key=catalog.version);raw=pp.read_bytes();packet=json.loads(raw)
    side=pp.with_suffix(pp.suffix+'.sha256')
    if side.exists() and side.read_text().split()[0]!=hashlib.sha256(raw).hexdigest():raise ValueError('Caption packet changed')
    source=Path(packet['video_ref']['path'])
    if packet['video_ref']['sha256']!=asset['sha256'] or sha(source)!=asset['sha256']:raise ValueError('Source differs from verified original')
    d=R/'social/bluesky-threads'/key;d.mkdir(parents=True,exist_ok=True)
    if (d/'manifest.json').exists():
        old=json.loads((d/'manifest.json').read_text())
        if old['source_sha256']!=asset['sha256'] or old['caption_packet_sha256']!=hashlib.sha256(raw).hexdigest():raise ValueError('Existing thread is bound to different content; reconcile without overwriting')
        for part in old['parts']:
            path=Path(part['path'])
            if sha(path)!=part['sha256'] or path.stat().st_size!=part['bytes']:raise ValueError('Existing thread part changed')
        print(json.dumps({'manifest':str(d/'manifest.json'),'parts':len(old['parts']),'state':old['state'],'reused_without_modification':True}));return
    if not list(d.glob('part-*.mp4')):
        subprocess.run(['nice','-n','10','ffmpeg','-v','error','-nostdin','-i',str(source),'-map','0:v:0','-map','0:a:0','-c','copy','-f','segment','-segment_time','55','-reset_timestamps','1','-segment_format_options','movflags=+faststart',str(d/'part-%03d.mp4')],check=True)
    paths=sorted(d.glob('part-*.mp4'));original=packet_streams([source]);parts=packet_streams(paths)
    if original!=parts:raise ValueError('Segment packet sequence does not exactly cover original streams')
    caption=packet['caption'];chunks=[];remaining=caption
    # Preserve every caption character, including credit URLs; only insert part labels.
    for i in range(len(paths)-1):
        maximum=270
        if len(remaining)<=maximum:chunk=remaining
        else:
            cut=max(remaining.rfind('\n',0,maximum),remaining.rfind(' ',0,maximum))
            if cut<0:raise ValueError('Caption contains an unbreakable overlong unit')
            chunk=remaining[:cut+1]
        chunks.append(chunk);remaining=remaining[len(chunk):]
    if remaining or ''.join(chunks)!=caption:raise ValueError('Need more segments to preserve full caption')
    texts=[f'{key}/333 · Part 1/{len(paths)}\nFull original: {asset["url"]}']+[f'{key}/333 · Part {i+2}/{len(paths)}\n'+s for i,s in enumerate(chunks)]
    rows=[]
    for i,path in enumerate(paths):
        info=probe(path);duration=float(info['format']['duration']);size=path.stat().st_size
        if duration>60 or size>50_000_000 or len(texts[i])>300:raise ValueError('Segment exceeds Metricool Bluesky limit')
        rows.append({'part':i+1,'path':str(path),'sha256':sha(path),'bytes':size,'duration_seconds':duration,'text':texts[i],'caption_fragment':None if i==0 else chunks[i-1]})
    out={'schema':'sapp0-bluesky-complete-video-thread-v1','seq':a.seq,'state':'LOCAL_VALIDATED_NOT_SCHEDULED','source_sha256':asset['sha256'],'full_original_url':asset['url'],'caption_packet':str(pp),'caption_packet_sha256':hashlib.sha256(raw).hexdigest(),'caption_preserved_exactly':True,'coverage':'Every encoded video and audio packet matches the original in per-stream order; no source packet omitted or duplicated. Copy-codec segmentation only.','packet_streams':{k:{'packets':len(v),'ordered_hash_sha256':hashlib.sha256('\n'.join(v).encode()).hexdigest()} for k,v in original.items()},'parts':rows}
    atomic(d/'manifest.json',out);print(json.dumps({'manifest':str(d/'manifest.json'),'parts':len(rows),'durations':[x['duration_seconds'] for x in rows],'text_lengths':[len(x['text']) for x in rows]}))

if __name__=='__main__':main()
