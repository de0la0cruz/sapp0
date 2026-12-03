"""Independently recognize local French audio and compare the complete spoken script."""
import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path
import mlx_whisper
from rapidfuzz.distance import Levenshtein

ROOT=Path(__file__).resolve().parent
SNAP=Path.home()/".cache/huggingface/hub/models--mlx-community--whisper-large-v3-turbo/snapshots/a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb"

def words(s):
    return re.findall(r"[a-z0-9]+", "".join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)))

def audit(path):
    receipt=json.loads(path.with_suffix('.json').read_bytes())
    assert hashlib.sha256(path.read_bytes()).hexdigest()==receipt['sha256']
    original=(path.parent/'french.txt').read_text()
    result=mlx_whisper.transcribe(str(path),path_or_hf_repo=str(SNAP),language="fr", temperature=0.0,
                                  condition_on_previous_text=False,verbose=None)
    ref,hyp=words(original),words(result['text'])
    wer=Levenshtein.distance(ref,hyp)/max(1,len(ref))
    evidence={'audio_sha256':receipt['sha256'],'reference_sha256':hashlib.sha256(original.encode()).hexdigest(),
              'model':SNAP.parent.parent.name,'revision':SNAP.name,'word_error_rate':round(wer,4),
              'reference_words':len(ref),'recognized_words':len(hyp),'text':result['text'],
              'segments':[{'start':v['start'],'end':v['end'],'text':v['text']} for v in result['segments']]}
    out=path.with_suffix('.speech-audit.json')
    out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
    print(path,round(wer,4),len(hyp),len(ref),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('episodes',type=int,nargs='+')
    for n in p.parse_args().episodes:
        for voice in ['female','male']:
            audit(ROOT/'episodes'/f'{n:03}'/(voice+'.mp3'))
