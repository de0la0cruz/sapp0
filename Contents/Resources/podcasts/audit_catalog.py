"""Check every requested episode, script, provenance and complete audio decoding independently."""
import argparse
import concurrent.futures
import hashlib
import json
import subprocess
from pathlib import Path
from produce import ROOT, RUNTIME, FFMPEG, FFPROBE, hash_file, load_episodes, read_ref, now, write_json

def verify(row):
    folder=ROOT/'episodes'/f"{row['seq']:03}"
    script=json.loads((folder/'script.json').read_bytes())
    text=(folder/'french.txt').read_bytes()
    text_hash=hashlib.sha256(text).hexdigest()
    if script['text_sha256']!=text_hash or script['source_receipt']!=row['source_receipt']:
        raise ValueError('Episode and frozen source receipt differ')
    if row['original_language']=='French':
        body=read_ref(row['source_text']).decode().strip().rsplit('\n',2)[0].strip().encode()
        if hashlib.sha256(body).hexdigest()!=script['french_body_sha256'] or body not in text:
            raise ValueError("Canonical French body differs")
    else:
        pairs=json.loads((folder/'translation-alignment.json').read_bytes())
        src=[row['source_title'],*row['body'].split('\n\n')]
        if [item['source'] for item in pairs]!=src:
            raise ValueError('English source paragraph alignment differs')
        french='\n\n'.join(x['french'] for x in pairs[1:]).encode()
        if hashlib.sha256(french).hexdigest()!=script['french_body_sha256'] or french not in text:
            raise ValueError('Translated French body differs')
    checks={}
    for label,expected in [('female',('Jessica',0)),('male',('Pierre',1))]:
        rec=json.loads((folder/(label+'.json')).read_bytes())
        audio=folder/(label+'.mp3')
        checksum=hash_file(audio)
        if (rec['edition']!=label or (rec['speaker'],rec['speaker_id'])!=expected or
                rec['sha256']!=checksum or rec['text_sha256']!=text_hash or rec['bytes']!=audio.stat().st_size):
            raise ValueError(f'Unmatched {label} audio, speaker or text hashes')
        probe=json.loads(subprocess.check_output([FFPROBE,'-v','error','-show_streams','-show_format','-of','json',str(audio)]))
        stream=probe['streams'][0]
        duration=float(probe['format']['duration'])
        if (len(probe['streams'])!=1 or stream['codec_name']!='mp3' or stream['channels']!=1 or
                abs(duration-rec['duration_seconds'])>0.02):
            raise ValueError(f'Unexpected {label} audio format or duration')
        subprocess.run([FFMPEG,'-nostdin','-v','error','-xerror','-threads','1','-i',str(audio),'-f','null','-'],
                       capture_output=True,check=True)
        checks[label]={'duration_seconds':round(duration,3),'sha256':checksum,'bytes':audio.stat().st_size}
    if checks['male']['sha256']==checks['female']['sha256']:raise ValueError('The editions are identical')
    return {'seq':row['seq'],'artist':row['artist'],'script_sha256':text_hash,
            'eligible':script.get('publication_ready',script['mode']=='canonical French'),'editions':checks}

def audit(scope):
    rows=load_episodes()
    selected=[r for r in rows.values() if scope=='all' or r['original_language']=='French']
    complete=[]
    failures={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        jobs={pool.submit(verify,r):r['seq'] for r in selected}
        for task in concurrent.futures.as_completed(jobs):
            try:complete.append(task.result())
            except Exception as exc:failures[jobs[task]]=repr(exc)
    complete.sort(key=lambda r:r['seq'])
    totals={label:round(sum(r['editions'][label]['duration_seconds'] for r in complete),3) for label in ['female','male']}
    report={'scope':scope,'at':now(),'expected_episodes':len(selected),'verified_pairs':len(complete),'failures':failures,
            'approved_pairs':sum(r['eligible'] for r in complete),'duration_seconds':totals,'episodes':complete}
    dest=ROOT/'evidence'/f"{scope}-catalog-{now().replace(':','').replace('+','_')}.json"
    write_json(dest,report)
    if scope=='all' and len(complete)==333 and not failures:
        write_json(RUNTIME/'completed-catalog-audit.json',{'path':str(dest),'sha256':hash_file(dest),'date':now()})
    print(f"{len(complete)}/{len(selected)} pairs verified. {len(failures)} errors. {dest}",flush=True)
    if failures:print(failures,flush=True)
    return bool(failures)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--scope',choices=('all','native'),default='all')
    raise SystemExit(audit(p.parse_args().scope))
