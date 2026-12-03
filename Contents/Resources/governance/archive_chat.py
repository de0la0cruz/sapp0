#!/usr/bin/env python3
"""Archive visible user and assistant messages from a chosen, owner-local Codex chat."""
import argparse
import collections
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from intake import atomic_text, classify, default_data, protected_text, utcnow

SKIP = ("<external_codex_apps_", "<environment_context", "<subagent_notification", "<codex_delegation", "<permissions_instructions")
AMBIENT = re.compile(r"<in-app-browser-context\b[^>]*>.*?</in-app-browser-context>\s*", re.S | re.I)
SENSITIVE_REPLY = re.compile(r"(?i)(?:six.digit|one.time|sign.in|authentication|verification)\s+(?:code|passcode)")
PROMPT_LEAK = re.compile(r"(?m)^\s*(?:<(?:(?:system|developer)_?(?:message|instructions)?|environment_context)\b|# Valid channels:)")


def clean(text):
    text=AMBIENT.sub("",text).strip()
    if not text or text.startswith(SKIP):
        return ""
    if text.startswith("<send_user_message_question_reply>"):
        try:
            body=text.split(">",1)[1].split("</send_user_message_question_reply>",1)[0]
            answers=json.loads(body)
            values=[]
            for entry in answers:
                question=entry.get("question","")
                answer=entry.get("answer","")
                if SENSITIVE_REPLY.search(question) and re.search(r"(?<!\d)\d{4,10}(?!\d)",answer):
                    answer="[Authentication code withheld.]"
                values.append("Question\n"+protected_text(question)+"\nAnswer\n"+protected_text(answer))
            text="\n\n".join(values)
        except (TypeError,ValueError,AttributeError):
            return "[Unparsed structured reply withheld.]"
    if PROMPT_LEAK.search(text):
        return "[Embedded internal context withheld.]"
    if re.fullmatch(r"\s*[\d -]{4,12}\s*",text):
        return "[Unlabelled numeric input withheld.]"
    return protected_text(text)


def archive(source, output, thread_id):
    if not re.fullmatch(r"[A-Fa-f0-9-]{36}",thread_id):
        raise ValueError("Thread ID must be a UUID.")
    source=Path(source).resolve()
    if thread_id not in source.name or not source.is_file():
        raise ValueError("Choose the local rollout file matching this chat UUID.")
    output=Path(output).expanduser().resolve()
    public=Path(__file__).resolve().parents[3]
    if output==public or public in output.parents:
        raise ValueError("Choose a private folder outside the application bundle.")
    output.mkdir(mode=0o700,parents=True,exist_ok=True)
    counts=collections.Counter()
    decision_counts=collections.Counter()
    first=last=None
    cutoff=source.stat().st_size
    stream_hash=hashlib.sha256()
    with tempfile.NamedTemporaryFile(mode="wb",dir=output,delete=False) as target:
        name=Path(target.name)
        try:
            with source.open("rb") as log:
                while log.tell()<cutoff:
                    line=log.readline()
                    if not line.endswith(b"\n") or log.tell()>cutoff:
                        break
                    # Filter before parsing to skip the large tool telemetry records.
                    if b'"role":"user"' not in line and b'"role":"assistant"' not in line and b'"role": "user"' not in line and b'"role": "assistant"' not in line:
                        continue
                    row=json.loads(line)
                    item=row.get("payload",{})
                    if row.get("type")!="response_item" or item.get("type")!="message":
                        continue
                    role=item.get("role")
                    if role not in ("user","assistant"):
                        continue
                    if role=="assistant" and item.get("phase") not in ("commentary","final_answer","final"):
                        continue
                    pieces=[p["text"] for p in item.get("content",[])
                            if p.get("type") in ("input_text","output_text","text") and isinstance(p.get("text"),str)]
                    body=clean("\n".join(pieces))
                    if not body:
                        counts["ambient_excluded"]+=1
                        continue
                    stamp=row.get("timestamp")
                    category="instruction" if role=="user" else "action"
                    decisions=classify(body,category)
                    entry={"ordinal":counts["user"]+counts["assistant"]+1,"time":stamp,"role":role,
                           "phase":item.get("phase"),"text":body,"review":decisions}
                    encoded=(json.dumps(entry,ensure_ascii=False,separators=(",",":"))+"\n").encode()
                    target.write(encoded)
                    stream_hash.update(encoded)
                    counts[role]+=1
                    if "withheld" in body:
                        counts["contains_withheld_marker"]+=1
                    decision_counts.update(k for k,v in decisions.items() if v)
                    first=first or stamp
                    last=stamp
            target.flush()
            os.fsync(target.fileno())
            digest=stream_hash.hexdigest()
            destination=output/(thread_id+"-"+digest[:16]+".jsonl")
            if destination.exists():
                with destination.open("rb") as f:
                    existing_hash=hashlib.sha256()
                    for block in iter(lambda:f.read(1048576), b""):
                        existing_hash.update(block)
                if existing_hash.hexdigest()!=digest:
                    raise ValueError("Existing archive filename has unexpected content.")
            else:
                os.link(name,destination)
        finally:
            name.unlink(missing_ok=True)
    manifest={"schema":"sapp0.private-visible-chat.v1","thread":thread_id,"archive":destination.name,
              "source_bytes_at_start":cutoff,"first_time":first,"last_time":last,"built_utc":utcnow(),
              "sha256":digest,"counts":dict(counts),"decisions":dict(decision_counts),
              "coverage":"Visible local user and assistant messages at the snapshot boundary. Ambient UI, tool and reasoning records omitted. Credential-bearing material withheld. Historic review tags describe messages and confer no execution or publication authorization."}
    atomic_text(output/"latest.json",json.dumps(manifest,indent=2)+"\n")
    return manifest


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thread",required=True)
    parser.add_argument("--source",type=Path)
    parser.add_argument("--output",type=Path,default=default_data().parent/"history")
    args=parser.parse_args()
    try:
        if args.source:
            path=args.source
        else:
            matches=list((Path.home()/".codex"/"sessions").glob("**/rollout-*-"+args.thread+".jsonl"))
            if len(matches)!=1:
                raise ValueError("Specify exactly one matching local rollout with --source.")
            path=matches[0]
        print(json.dumps(archive(path,args.output,args.thread),sort_keys=True))
    except (OSError,ValueError) as error:
        sys.exit(str(error))
