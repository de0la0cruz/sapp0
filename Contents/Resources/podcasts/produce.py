"""Resume the two French podcast editions against the frozen 333-essay source ledger."""
import argparse
import concurrent.futures
import datetime
import fcntl
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import wave

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from narration_policy import NarrationPolicyError, require_generation_provider
RUNTIME = Path.home() / "Library/Application Support/Sapp0/podcast-runtime"
BASE = Path.home() / "Documents/Codex/2026-10-29/dow/outputs/series-verification-20261126T154452ET"
BUNDLED = ROOT / "sources"
INDEX = BUNDLED / "READINESS_001_333.v4.json"
if not INDEX.is_file():
    INDEX = BASE / INDEX.name
INDEX_HASH = "60864ebfd79d76a4fb0584d8e17fc70e81b0a059c1b6b77e7f7027c17153cc06"
EPISODES = ROOT / "episodes"
MODEL = RUNTIME / "upmc/fr_FR-upmc-medium.onnx"
MODEL_HASH = "5fb1f33170653efe62f5d209d7c89743c5402e24e6010cb0b66cd39ec836e315"
CONFIG_HASH = "ee6df9a4ee72b042c0f8dc666bf3045c8a0c126c71b7bc5e45d2c61bcbdf8954"
EDITION = {"female": ("Jessica", 0, "voix féminine"), "male": ("Pierre", 1, "voix masculine")}
VOICE_CREDIT = "Voix de synthèse Piper UPMC. Corpus de Jessica Durand et de Pierre Chauvin, UPMC / ISIR, CC BY-SA 4.0."
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
voice = None


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def hash_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for buf in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(buf)
    return h.hexdigest()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".saving-", delete=False) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
        temp = stream.name
    os.replace(temp, path)


def write_json(path, value):
    atomic(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def write_versioned_evidence(path, value):
    """Retain previous findings when a media revision changes the evidence."""
    if path.is_file():
        previous = json.loads(path.read_bytes())
        if {k:v for k,v in previous.items() if k != "date"} == {k:v for k,v in value.items() if k != "date"}:
            return
        archive = ROOT / "archive" / "evidence-versions" / (hash_file(path) + ".json")
        if not archive.is_file():
            atomic(archive, path.read_bytes())
    write_json(path, value)


def read_ref(ref):
    archived = BUNDLED / "objects" / ref["sha256"]
    data = (archived if archived.is_file() else Path(ref["path"])).read_bytes()
    if digest(data) != ref["sha256"]:
        raise ValueError(f"Source checksum mismatch: {ref['path']}")
    return data


def load_episodes():
    index = INDEX.read_bytes()
    if digest(index) != INDEX_HASH:
        raise ValueError("The active 333-series input index has changed.")
    rows = {}
    for entry in json.loads(index)["records"]:
        receipt = json.loads(read_ref(entry["receipt"]))
        seq = entry["seq"]
        if receipt["seq"] != seq:
            raise ValueError(f"Receipt sequence mismatch: {seq}")
        rec = receipt["record"]
        markdown = read_ref(rec["transcript"]).decode()
        def header(key):
            hit = re.search("^" + key + r': (".*")$', markdown, re.M)
            if not hit:
                raise ValueError(f"Missing {key} in {seq}")
            return json.loads(hit[1])
        preferred = receipt["spoken_original" if rec["language"] == "French" else "spoken_english"]
        text = read_ref(preferred).decode().strip()
        body, credit, disclaimer = text.rsplit("\n", 2)
        if not re.match(r"^(Photo|Painting|Illustration):", credit) or not disclaimer.startswith("No endorsement by "):
            raise ValueError(f"Unexpected closing lines in {seq}")
        rows[seq] = dict(seq=seq, artist=header("artist"), original_language=rec["language"],
                         source_title=header("essay_title" if rec["language"] == "French" else "essay_title_en"),
                         body=body.strip(), source_receipt=entry["receipt"], source_text=preferred,
                         source_essay=rec["transcript"], credit=credit, disclaimer=disclaimer)
    if set(rows) != set(range(1, 334)):
        raise ValueError("Incomplete or duplicate series source rows")
    return rows


def prepare_script(row, dest):
    metadata_path = dest / "script.json"
    script_path = dest / "french.txt"
    if metadata_path.is_file() and script_path.is_file():
        metadata = json.loads(metadata_path.read_bytes())
        if (metadata["source_receipt"] == row["source_receipt"] and
                metadata["text_sha256"] == hash_file(script_path)):
            return metadata, script_path.read_text()
        raise ValueError("Existing script differs from its receipt.")
    original = row["original_language"] == "French"
    paragraphs = re.split(r"\n\s*\n", row["body"])
    if original:
        title = row["source_title"]
        body = row["body"]
        mode = "canonical French"
        alignment = None
    else:
        from editorial import review_translation
        source = [row["source_title"], *paragraphs]
        revised = review_translation(row["seq"], source, row["source_text"]["sha256"])
        out = revised["segments"]
        overrides_path = ROOT / "revisions" / "source-checked-corrections-v1.json"
        if overrides_path.is_file():
            correction = json.loads(overrides_path.read_bytes()).get(str(row["seq"]))
            if correction:
                original_hash = digest(json.dumps(out, ensure_ascii=False).encode())
                if (original_hash != correction["before_segments_sha256"] or
                        correction["source_sha256"] != row["source_text"]["sha256"]):
                    raise ValueError("Editorial correction differs from pinned source or initial translation")
                out = correction["segments"]
                if len(out) != len(source):
                    raise ValueError("Corrected translation lost source paragraphs")
                revised = dict(revised, model="Codex supervised translation", editorially_flagged=False,
                               outstanding_model_notes=[])
        alignment = [{"source":a,"french":b} for a,b in zip(source,out)]
        title, body = out[0], "\n\n".join(out[1:])
        mode = "French literary translation of verified English"
    credit = row["credit"].split(" — http")[0]
    credit = re.sub(r"\s*\(https?://[^)]*\)", "", credit)
    credit = credit.replace("Photo:", "Photographie :").replace("Painting:", "Peinture :")
    credit = credit.replace("Public domain", "domaine public").replace("via Wikimedia Commons", "via Wikimédia Commons")
    credit_overrides = ROOT / "revisions" / "spoken-credit-corrections-v1.json"
    if credit_overrides.is_file():
        replacement = json.loads(credit_overrides.read_bytes()).get(str(row["seq"]))
        if replacement:
            if digest(row["credit"].encode()) != replacement["source_credit_sha256"]:
                raise ValueError("Spoken credit correction differs from the frozen image attribution")
            credit = replacement["spoken"]
    intro = f"Qu’est-ce que l’athéologie ? Épisode {row['seq']}. {row['artist']}. {title.rstrip('.!?')}."
    closing = f"Ni {row['artist']} ni ses ayants droit ne parrainent cet épisode."
    text = "\n\n".join([intro, body, credit.rstrip(".") + ".", closing]) + "\n"
    meta = {k:v for k,v in row.items() if k != "body"}
    meta.update(title=title, mode=mode, french_body_sha256=digest(body.encode()), text_sha256=digest(text.encode()),
                text_path=str(script_path), translation_engine=None if original else revised["model"],
                linguistic_review="canonical French essay" if original else
                    ("Codex bilingual source comparison complete" if revised["model"]=="Codex supervised translation" else
                     "independent model flagged passages" if revised["editorially_flagged"] else "independent bilingual model review complete"),
                editorial_notes=[] if original else revised["outstanding_model_notes"],
                publication_ready=original or not revised["editorially_flagged"],
                voice_credit=VOICE_CREDIT, created=now())
    atomic(script_path, text.encode())
    if alignment is not None:
        write_json(dest / "translation-alignment.json", alignment)
    write_json(metadata_path, meta)
    return meta, text


def get_voice():
    require_generation_provider('piper', 'local')
    global voice
    if voice is None:
        import onnxruntime
        from piper import PiperVoice
        from piper.config import PiperConfig
        cfg = json.loads(Path(str(MODEL) + ".json").read_bytes())
        if cfg["speaker_id_map"] != {"jessica": 0, "pierre": 1}:
            raise ValueError("Unexpected speaker mapping.")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        session = onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])
        voice = PiperVoice(session=session, config=PiperConfig.from_dict(cfg), download_dir=RUNTIME)
    return voice


def render(seq, label, metadata, text, dest):
    name, speaker, edition = EDITION[label]
    receipt = dest / f"{label}.json"
    output = dest / f"{label}.mp3"
    if receipt.exists():
        old = json.loads(receipt.read_bytes())
        if (old["text_sha256"] == metadata["text_sha256"] and old["sha256"] == hash_file(output)
                and old["model_sha256"] == MODEL_HASH):
            return old
        raise ValueError(f"Conflict with previously rendered {output}")
    require_generation_provider('piper', 'local')
    from piper import SynthesisConfig
    last_words = text.split()
    synth = get_voice()
    config = SynthesisConfig(speaker_id=speaker, length_scale=1.0, noise_scale=0.5, noise_w_scale=0.333)
    with tempfile.TemporaryDirectory(dir=dest, prefix=".render-") as temp:
        wav_path = Path(temp) / "voice.wav"
        encoded = Path(temp) / "episode.mp3"
        chunks = 0
        with wave.open(str(wav_path), "wb") as stream:
            stream.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            for paragraph in text.strip().split("\n\n"):
                rendered = 0
                for part in synth.synthesize(paragraph, syn_config=config):
                    stream.writeframesraw(part.audio_int16_bytes)
                    stream.writeframesraw(b"\0\0" * 3307)
                    chunks += 1
                    rendered += len(part.audio_int16_bytes)
                if not rendered:
                    raise ValueError("No samples for a paragraph")
                stream.writeframesraw(b"\0\0" * 4410)
        title = f"{seq:03} · {metadata['artist']} · {metadata['title']} ({edition})"
        comment = f"{metadata['credit']} | {metadata['disclaimer']} | {VOICE_CREDIT}"
        subprocess.run([FFMPEG,"-nostdin","-v","error","-i",str(wav_path),"-af","loudnorm=I=-19:TP=-1.5:LRA=11",
                        "-threads","1","-ar","44100","-ac","1","-c:a","libmp3lame","-b:a","96k",
                        "-metadata","title="+title,"-metadata","artist=Edgar de la Cruz","-metadata","language=fra",
                        "-metadata","album=Qu’est-ce que l’athéologie ?","-metadata","comment="+comment,
                        "-metadata",f"track={seq}/333",str(encoded)],check=True,capture_output=True)
        info = json.loads(subprocess.check_output([FFPROBE,"-v","error","-show_streams","-show_format","-of","json",str(encoded)]))
        audio = info["streams"][0]
        duration = float(info["format"]["duration"])
        if (len(info["streams"]) != 1 or audio["codec_name"] != "mp3" or audio["channels"] != 1 or
                int(audio["sample_rate"]) != 44100 or not len(last_words)*0.16 < duration < len(last_words)*2):
            raise ValueError(f"Unexpected decoded stream or duration: {duration}")
        decoded = subprocess.run([FFMPEG,"-nostdin","-hide_banner","-nostats","-xerror","-i",str(encoded),
                                  "-af","volumedetect","-f","null","-"],capture_output=True,check=True)
        rms = re.search(rb"mean_volume: (-?[\d.]+) dB",decoded.stderr)
        if not rms or not -40 < float(rms[1]) < -4:
            raise ValueError("Decoded speech level out of range.")
        data = dict(sequence=seq, edition=label, speaker=name, speaker_id=speaker, title=title,
                    language="fr-FR", path=str(output), bytes=encoded.stat().st_size, sha256=hash_file(encoded),
                    text_sha256=metadata["text_sha256"], model_sha256=MODEL_HASH, duration_seconds=round(duration,3),
                    synthesized_chunks=chunks, decoded_mean_dbfs=float(rms[1]), codec="mp3", sample_rate=44100,
                    full_decode_verified=True, verified_at=now(), publication="local", source_credit=metadata["credit"])
        if output.exists():
            # Only possible if interrupted between publishing complete bytes and committing receipt.
            # Preserve orphan bytes without claiming they are the approved render.
            orphan = dest / f"{label}.orphan-{hash_file(output)[:16]}.mp3"
            if orphan.exists():
                if hash_file(orphan) != hash_file(output):
                    raise ValueError("Orphan hash conflict")
                output.unlink()
            else:
                output.rename(orphan)
        os.replace(encoded, output)
        write_json(receipt, data)
    return data


def produce(row):
    require_generation_provider('piper', 'local')
    dest = EPISODES / f"{row['seq']:03}"
    dest.mkdir(exist_ok=True, parents=True)
    meta, text = prepare_script(row, dest)
    return [render(row["seq"], label, meta, text, dest) for label in EDITION]


def snapshot(rows, errors, active, running):
    store = []
    completed = {"female":0,"male":0}
    pairs = scripts = release_eligible = 0
    unresolved = {}
    for seq, row in rows.items():
        dest = EPISODES / f"{seq:03}"
        item = {"seq":seq,"artist":row["artist"],"title":row["source_title"],"editions":{}}
        meta = dest / "script.json"
        if meta.exists():
            script = json.loads(meta.read_bytes())
            item.update(title=script["title"],mode=script["mode"],linguistic_review=script["linguistic_review"],publication_ready=script.get("publication_ready", script["mode"]=="canonical French"))
            scripts += 1
        for label in EDITION:
            path = dest / f"{label}.json"
            if path.exists():
                receipt = json.loads(path.read_bytes())
                audio = Path(receipt["path"])
                if audio.is_file() and audio.stat().st_size == receipt["bytes"]:
                    item["editions"][label] = {k:receipt[k] for k in ("path","sha256","duration_seconds","speaker","verified_at")}
                    completed[label] += 1
        complete = len(item["editions"]) == 2
        pairs += complete
        release_eligible += complete and item.get("publication_ready",False)
        if seq in errors and not complete:
            item["error"] = errors[seq]
            unresolved[seq] = errors[seq]
        store.append(item)
    total = sum(completed.values())
    status = dict(schema=1, updated=now(),running=running,pid=os.getpid() if running else None,
                  goal_episodes=333,goal_editions=666,source_index=str(INDEX),source_index_sha256=INDEX_HASH,
                  verified_editions=total,verified_pairs=pairs,release_eligible_pairs=release_eligible,held_pairs=pairs-release_eligible,scripts_ready=scripts,by_edition=completed,
                  active=sorted(active),errors={str(k):v for k,v in unresolved.items()},rows=store)
    write_json(RUNTIME/"status.json",status)
    return status


def run(jobs, only):
    require_generation_provider('piper', 'local')
    marker=ROOT/".worker.lock"
    with marker.open("rb" if marker.exists() else "a+") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("The podcast worker is already running.",flush=True)
            return
        if hash_file(MODEL) != MODEL_HASH or hash_file(str(MODEL)+".json") != CONFIG_HASH:
            raise ValueError("Piper voice or speaker configuration checksum differs.")
        rows = load_episodes()
        working = [rows[x] for x in only] if only else list(rows.values())
        # Bring one original-language pair online immediately, then continue in episode order.
        working.sort(key=lambda r:(0 if r["seq"] in (28,1) else 1 if r["original_language"]=="French" else 2,r["seq"]))
        errors = {}
        active = {}
        queue = iter(working)
        snapshot(rows,errors,active,True)
        with concurrent.futures.ProcessPoolExecutor(max_workers=jobs,mp_context=multiprocessing.get_context("spawn")) as pool:
            while True:
                while len(active)<jobs:
                    item=next(queue,None)
                    if item is None:
                        break
                    future=pool.submit(produce,item)
                    active[future]=item["seq"]
                if not active:
                    break
                done,_=concurrent.futures.wait(active,timeout=10,return_when=concurrent.futures.FIRST_COMPLETED)
                for future in done:
                    seq=active.pop(future)
                    try:
                        future.result()
                        print(f"{now()} {seq:03} both editions verified",flush=True)
                    except Exception as exc:
                        errors[seq]=str(exc)[:800]
                        print(f"{now()} {seq:03} failed: {exc}",flush=True)
                snapshot(rows,errors,active.values(),True)
        final_status = snapshot(rows,errors,[],False)
        print(json.dumps({k:v for k,v in final_status.items() if k!="rows"}),flush=True)
        return bool(final_status["errors"])


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs",type=int,default=4,choices=range(1,9))
    parser.add_argument("--only",type=int,nargs="+",choices=range(1,334),metavar="NNN")
    args=parser.parse_args()
    try:
        raise SystemExit(run(args.jobs,args.only))
    except NarrationPolicyError as exc:
        print(json.dumps({'state': 'HELD_BY_OWNER_PROVIDER_POLICY', 'reason': str(exc)}), flush=True)
        raise SystemExit(2)
