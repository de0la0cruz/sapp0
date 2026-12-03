"""Join current audio proofs to ASR and review every substantial contiguous recognition gap."""
from pathlib import Path
import json
import statistics
from rapidfuzz.distance import Levenshtein
from audit_speech import words
from produce import ROOT,RUNTIME,hash_file,now,write_versioned_evidence

def longest_deletion(source,hypothesis):
    operations=Levenshtein.opcodes(source,hypothesis)
    return max((op.src_end-op.src_start for op in operations if op.tag=='delete'),default=0)

def review():
    base=ROOT/'evidence'
    audit=json.loads((RUNTIME/'completed-catalog-audit.json').read_bytes())
    assert hash_file(audit['path'])==audit['sha256']
    tech=json.loads(Path(audit['path']).read_bytes())
    assert tech['verified_pairs']==tech['approved_pairs']==333 and not tech['failures']
    sr=base/'spoken-catalog-complete.json'
    ranked=json.loads(sr.read_bytes())['ranked_by_word_error_rate']
    observed={(r['seq'],r['edition']):r for r in ranked}
    assert len(observed)==666
    rates=[];secondary=[];pending=[]
    for ep in tech['episodes']:
        folder=ROOT/'episodes'/f"{ep['seq']:03}"
        reference=words((folder/'french.txt').read_text())
        for edition,media in ep['editions'].items():
            item=observed[ep['seq'],edition]
            p=folder/(edition+'.speech-audit.json')
            proof=json.loads(p.read_bytes())
            assert (media['sha256']==item['audio_sha256']==proof['audio_sha256'] and
                    proof['reference_sha256']==ep['script_sha256'] and item['proof_sha256']==hash_file(p))
            gap=longest_deletion(reference,words(proof['text']))
            rates.append(proof['word_error_rate'])
            if gap<8 and proof['word_error_rate']<.10:
                continue
            alternative=folder/(edition+'.windowed-speech-audit.json')
            if not alternative.is_file():
                pending.append([ep['seq'],edition,'Additional observation needed'])
                continue
            extra=json.loads(alternative.read_bytes())
            assert extra['audio_sha256']==media['sha256'] and extra['reference_sha256']==ep['script_sha256']
            residual=longest_deletion(reference,words(' '.join(s['text'] for s in extra['segments'])))
            row=dict(seq=ep['seq'],edition=edition,initial_wer=proof['word_error_rate'],
                     windowed_wer=extra['word_error_rate'],initial_longest_omission=gap,
                     windowed_longest_omission=residual,report=str(alternative),report_sha256=hash_file(alternative))
            secondary.append(row)
            if residual>=8 or extra['word_error_rate']>=.10:
                pending.append([ep['seq'],edition,'Additional source review needed'])
    out=base/'spoken-coverage-review.json'
    write_versioned_evidence(out,{'date':now(),'editions':len(rates),'whole_audio_recognitions':len(rates),
        'whole_recognition_median_word_error_rate':statistics.median(rates),
        'whole_recognition_range':[min(rates),max(rates)],'actual_catalog':audit,'whole_recognition_report':str(sr),
        'whole_recognition_report_sha256':hash_file(sr),'targeted_checks':secondary,'pending':pending,
        'screening_method':'Compare case- and accent-normalized text for all recordings. Independently re-recognize any edition with 10% or higher word error rate or at least eight contiguous missing reference words, using another Whisper model with short quiet-boundary windows. Orthographic, numerals and name differences can remain. These are machine observations.',
        'human_listening_reviewed':False})
    print(out,hash_file(out),len(rates),len(secondary),len(pending))
    return bool(pending)

if __name__=='__main__':
    raise SystemExit(review())
