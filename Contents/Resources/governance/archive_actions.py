#!/usr/bin/env python3
"""Index local historical tool invocations without storing arguments, output or private identifiers."""
import argparse
import collections
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from intake import atomic_text, classify, default_data, record, utcnow


def label(value):
    return value if isinstance(value,str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]{0,110}",value) else "unlabelled"


def operation(item):
    name=label(item.get("name"))
    # A stored function wrapper can contain several follow-on calls. Keep working descriptions private.
    body=(item.get("arguments") or item.get("input") or "")
    nested=sorted(set(re.findall(r"\btools\.([a-zA-Z][a-zA-Z0-9_]{1,100})\s*\(",body)))
    actions=" ".join([name,*nested]).lower()
    if "send_message" in actions or "spawn_agent" in actions:
        gloss="Coordinate the assigned operator and update active work"
    elif "goal" in actions:
        gloss="Review the master task list and current progress"
    elif any(x in actions for x in ["patch","write","create","edit","upload","publish"]):
        gloss="Review a requested change to a project artifact or destination"
    elif any(x in actions for x in ["shell","exec","command","terminal"]):
        gloss="Run or inspect local operations"
    else:
        gloss="Inspect an operational record"
    return name,nested,classify(gloss,"action")


def make_index(source, output, thread):
    source=Path(source)
    output=Path(output).resolve()
    public=Path(__file__).resolve().parents[3]
    if output==public or public in output.parents:
        raise ValueError("Choose a private folder outside the application.")
    output.mkdir(parents=True,mode=0o700,exist_ok=True)
    cutoff=source.stat().st_size
    calls=collections.OrderedDict()
    first=last=None
    with source.open("rb") as f:
        while f.tell()<cutoff:
            line=f.readline()
            if not line.endswith(b"\n") or f.tell()>cutoff:break
            if b'"response_item"' not in line[:150]:continue
            if not any(b in line[:165] for b in (b'"function_call',b'"custom_tool_call')):continue
            row=json.loads(line)
            if row.get("type")!="response_item":continue
            item=row.get("payload",{});kind=item.get("type");key=item.get("call_id")
            if not isinstance(key,str):continue
            if kind in ("function_call","custom_tool_call"):
                name,nested,decisions=operation(item)
                calls[key]={"ordinal":len(calls)+1,"time":row.get("timestamp"),"tool":name,
                            "nested_tools":nested,"returned_at":None,"review":decisions}
                first=first or row.get("timestamp")
                last=row.get("timestamp")
            elif kind in ("function_call_output","custom_tool_call_output") and key in calls:
                calls[key]["returned_at"]=row.get("timestamp")
    h=hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=output,delete=False) as temp:
        for action in calls.values():
            data=(json.dumps(action,separators=(",",":"))+"\n").encode()
            temp.write(data);h.update(data)
        temp.flush();os.fsync(temp.fileno())
        name=Path(temp.name)
    dest=output/(thread+"-actions-"+h.hexdigest()[:16]+".jsonl")
    try:
        if not dest.exists():os.link(name,dest)
        check=hashlib.sha256()
        with dest.open("rb") as f:
            for block in iter(lambda:f.read(1048576),b""):check.update(block)
        if check.hexdigest()!=h.hexdigest():raise ValueError("Existing index digest differs.")
    finally:
        name.unlink(missing_ok=True)
    info={"schema":"sapp0.private-action-index.v1","thread":thread,"archive":dest.name,"sha256":h.hexdigest(),
          "source_bytes_at_start":cutoff,"actions":len(calls),"with_tool_return":sum(bool(r["returned_at"]) for r in calls.values()),
          "first_time":first,"last_time":last,"built_utc":utcnow(),
          "coverage":"Local recorded tool-invocation metadata. Each row includes a reviewed tool category. A return record does not attest that its business outcome succeeded. Arguments, outputs, private call IDs, hidden reasoning and actor messages are excluded."}
    atomic_text(output/"latest-actions.json",json.dumps(info,indent=2)+"\n")
    return info


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--thread",required=True)
    parser.add_argument("--output",type=Path,default=default_data().parent/"history")
    args=parser.parse_args()
    try:
        if not re.fullmatch(r"[a-f0-9-]{36}",args.thread):raise ValueError("Invalid thread UUID.")
        matches=list((Path.home()/".codex"/"sessions").glob("**/rollout-*-"+args.thread+".jsonl"))
        if len(matches)!=1:raise ValueError("One matching local rollout is required.")
        index=make_index(matches[0],args.output,args.thread)
        digest=index["sha256"]
        record("Indexed historical owner-requested tool actions and validated the private inventory.",kind="action",
               task_id="SAPP0-ARCHIVE-ACTIONS",event_id="snapshot-actions."+digest[:24],state="verified",actor="discernment",evidence=digest)
        print(json.dumps(index,sort_keys=True))
    except (OSError,ValueError) as exc:
        sys.exit(str(exc))
