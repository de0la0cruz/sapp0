"""Resolve long recognition gaps using an independent, unprompted pass near quiet boundaries."""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

import mlx_whisper
from rapidfuzz.distance import Levenshtein
from audit_speech import ROOT, SNAP, words
from produce import FFMPEG, hash_file, write_json

LARGE=Path.home()/'.cache/huggingface/hub/models--mlx-community--whisper-large-v3-mlx/snapshots/49e6aa286ad60c14352c404340ded53710378a11'

def examine(path,model=LARGE):
    receipt=json.loads(path.with_suffix('.json').read_bytes())
    assert hash_file(path)==receipt['sha256']
    script=(path.parent/'french.txt').read_bytes()
    assert hashlib.sha256(script).hexdigest()==receipt['text_sha256']
    duration=receipt['duration_seconds']
    quiet=subprocess.run([FFMPEG,'-nostdin','-hide_banner','-nostats','-i',str(path),
                        '-af','silencedetect=noise=-45dB:d=0.12','-f','null','-'],capture_output=True,check=True)
    gaps=[(float(end)-float(length)/2) for end,length in
          re.findall(r'silence_end: ([\d.]+) \| silence_duration: ([\d.]+)',quiet.stderr.decode(errors='replace'))]
    cuts=[0.]
    while duration-cuts[-1]>26:
        target=cuts[-1]+21
        options=[g for g in gaps if abs(g-target)<4]
        cuts.append(min(options,key=lambda g:abs(g-target)) if options else target)
    cuts.append(duration)
    results=[]
    with tempfile.TemporaryDirectory() as tmp:
        for i,(a,b) in enumerate(zip(cuts,cuts[1:])):
            clip=Path(tmp)/f'{i:03}.wav'
            subprocess.run([FFMPEG,'-nostdin','-v','error','-i',str(path),'-af',f'atrim=start={a}:end={b},asetpts=PTS-STARTPTS',
                            '-ar','16000','-ac','1',str(clip)],capture_output=True,check=True)
            out=mlx_whisper.transcribe(str(clip),path_or_hf_repo=str(model),language='fr',initial_prompt=None,
                                       condition_on_previous_text=False,temperature=0.,verbose=None)
            results.append({'start':a,'end':b,'text':out['text'].strip()})
    expected=words(script.decode());recognized=words(' '.join(seg['text'] for seg in results))
    wer=Levenshtein.distance(expected,recognized)/len(expected)
    evidence={'audio_sha256':receipt['sha256'],'reference_sha256':receipt['text_sha256'],'model':model.parent.parent.name,
              'revision':model.name,'initial_prompt':None,'word_error_rate':round(wer,4),'recognized_words':len(recognized),
              'expected_words':len(expected),'segments':results}
    outpath=path.with_suffix('.windowed-speech-audit.json')
    write_json(outpath,evidence)
    print(path.parent.name,path.stem,round(wer,4),len(recognized),len(expected),flush=True)
    return evidence

if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('targets',nargs='+',type=Path)
    for path in cli.parse_args().targets: examine(path)
