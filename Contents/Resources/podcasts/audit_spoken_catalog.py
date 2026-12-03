"""Re-recognize every playable French edition and report differences for editorial inspection."""
import fcntl
import json
import time
from pathlib import Path
from audit_speech import audit
from produce import ROOT, RUNTIME, hash_file, now, write_json, write_versioned_evidence


def main():
    state = RUNTIME / "spoken-catalog-progress.json"
    failures = {}
    with (RUNTIME / "spoken-catalog.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while True:
            results = []
            for seq in range(1,334):
                folder = ROOT / "episodes" / f"{seq:03}"
                for edition in ("female","male"):
                    identity = f"{seq:03}/{edition}"
                    receipt = folder / (edition + ".json")
                    if not receipt.is_file():
                        continue
                    audio = folder / (edition + ".mp3")
                    proof = folder / (edition + ".speech-audit.json")
                    try:
                        source = json.loads(receipt.read_bytes())
                        observed = json.loads(proof.read_bytes()) if proof.is_file() else {}
                        if (observed.get("audio_sha256") != source["sha256"] or
                                observed.get("reference_sha256") != source["text_sha256"]):
                            audit(audio)
                            observed = json.loads(proof.read_bytes())
                        if observed["audio_sha256"] != source["sha256"]:
                            raise ValueError("Source changed during independent recognition")
                        results.append({"seq":seq, "edition":edition, "word_error_rate":observed["word_error_rate"],
                                        "audio_sha256":source["sha256"],"proof_sha256":hash_file(proof)})
                        failures.pop(identity,None)
                    except (OSError, ValueError, RuntimeError) as exc:
                        failures[identity] = str(exc)
                    if len(results) % 8 == 0:
                        write_json(state,{"date":now(), "recognized":len(results),"total":666,"errors":failures})
            if len(results) == 666 and not failures:
                # Revisit any episode atomically replaced while this long sweep was running.
                for item in results:
                    receipt = ROOT / "episodes" / f"{item['seq']:03}" / (item["edition"] + ".json")
                    if json.loads(receipt.read_bytes())["sha256"] != item["audio_sha256"]:
                        break
                else:
                    finalize(results,state)
                    return
                continue
            write_json(state,{"date":now(),"recognized":len(results),"total":666,"errors":failures})
            time.sleep(45)


def finalize(results, state):
    ranked = sorted(results,key=lambda item:item["word_error_rate"],reverse=True)
    report={"date":now(),"recognized":len(results),"total":666,"engine":"local unprompted Whisper large-v3-turbo",
            "scope":"Independent whole-file re-transcription compared with the actual spoken script; measured word differences include proper names, numerals and punctuation normalization.",
            "human_listening_reviewed":False,"ranked_by_word_error_rate":ranked}
    out=ROOT/"evidence"/"spoken-catalog-complete.json"
    write_versioned_evidence(out,report)
    write_json(state,{"date":now(),"recognized":666,"total":666,"errors":{},"report":str(out),"report_sha256":hash_file(out)})

if __name__ == "__main__":
    main()
