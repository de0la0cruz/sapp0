#!/usr/bin/env python3
"""Classify Sapp0 instructions and actions. The writable register stays in private app data."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
AREAS = ("git_tree", "master_task_list", "modus_operandi", "sop", "memory", "soul", "linked_app")
DOCUMENTS = {
    "git_tree": "GIT_TREE.md", "master_task_list": "MASTER_TASK_LIST.md",
    "modus_operandi": "MODUS_OPERANDI.md", "sop": "SOP.md", "memory": "MEMORY.md",
    "soul": "SOUL.md", "linked_app": "LINKED_APPS.md",
}
STATES = ("pending", "active", "verified", "held", "superseded", "historical")
RULES = {
    "git_tree": r"\b(app|application|code|git|branch|source tree|dashboard|script|launcher|library|build|implement|add feature|sqlite|classifier|website|bug|fix|config|integrat\w*|model provider)\b",
    "modus_operandi": r"\b(always|every action|each action|as a rule|parallel|sequen\w*|priority|first priority|coordinate|approv\w*|first thing|pause|resume|preserve|autonom\w*|oversee|supervis\w*|single uploader|never overwrite)\b",
    "sop": r"\b(sop|procedur\w*|step.by.step|every time|checklist|protocol|workflow|audit|verify|verification|rate.?limit\w*|receipt|retry|deduplic\w*|caption\w*|approval|play card|instruction manual)\b",
    "memory": r"\b(account|username|channel|destination|prefer\w*|first priority|supersed\w*|hand.?off|checkpoint|block\w*|rate.?limit\w*|verified|receipt|confirmed|preserve|arbor|vale|approval|language|french|podcast\w*|deadline|ownership)\b",
    "soul": r"\b(mission|soul|purpose|values|ethic\w*|editorial principle|core principle|creative identity)\b",
}
SECRETS = re.compile(r"(?i)(?:\b(?:password|passphrase|client[_ -]?secret|api[_ -]?key|access[_ -]?token|refresh[_ -]?token|authorization|one.time code|authentication code|verification code|bearer)\b.{0,24}?(?:\bis\b\s+|[=:]\s*|\bbearer\s+)[^\s,;]{2,}|\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|AIza[A-Za-z0-9_-]{25,}|xox[baprs]-[A-Za-z0-9_-]{12,})|-----BEGIN [^\n]*PRIVATE KEY-----|[?&](?:token|code|access_token|sig|signature|secret)=[^&\s]+|\b(?:bearer|basic)\s+[\w/.+=-]{12,})")
EMAIL = re.compile(r"(?i)[\w.+-]+@[\w.-]+\.[A-Z]{2,}")
LONG_SECRET = re.compile(r"\b(?:eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+|[A-Za-z0-9_+/-]{80,}={0,2})\b")


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_data():
    if os.environ.get("SAPP0_GOVERNANCE_DIR"):
        return Path(os.environ["SAPP0_GOVERNANCE_DIR"]).expanduser()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "Sapp0" / "private" / "governance"


def protected_text(text):
    if SECRETS.search(text) or re.search(r"(?is)\b(my|the|your|use this)\s+(?:[^\n]{0,15})?(password|passcode|secret key)\b.{0,25}\b(is|was)\b", text):
        return "[Credential-bearing entry withheld from this derivative.]"
    text = EMAIL.sub("[private account email]", text)
    text = re.sub(r"(?i)\b[\w.-]+\s+(?:at|@)\s+(?:gmail|icloud)\s+dot\s+com\b", "[private account email]", text)
    return LONG_SECRET.sub("[long identifier omitted]", text)


def classify(text, kind="instruction"):
    if kind not in {"instruction", "action"}:
        raise ValueError("kind must be instruction or action")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Provide a nonempty instruction or action.")
    matched = {a: bool(re.search(pattern, text, re.I)) for a, pattern in RULES.items()}
    matched["master_task_list"] = kind == "instruction" or bool(re.search(r"\b(complet\w*|finish\w*|block\w*|verified|publish\w*|post(?:ed|ing)?|failed|rendered|retry|held|resum\w*|deliver\w*|correction)\b", text, re.I))
    separate_product = bool(re.search(r"\b(separate|independent|standalone|own|new)\s+(?:sub[- ]?)?(?:app\b|application\b|git tree\b|repository\b|subtree\b)", text, re.I))
    matched["linked_app"] = separate_product
    if separate_product:
        matched["git_tree"] = True
    return {area: bool(matched[area]) for area in AREAS}


def plan(text, kind="instruction", overrides=None):
    derived = classify(text, kind)
    for area, value in (overrides or {}).items():
        if area not in derived or type(value) is not bool:
            raise ValueError("Overrides must map a known decision area to a boolean.")
        derived[area] = value
    return derived


def initialize(path):
    path = Path(path).expanduser()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = path / "register.sqlite3"
    descriptor = os.open(database, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(descriptor, 0o600)
    finally:
        os.close(descriptor)
    conn = sqlite3.connect(database, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS events(
        event_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, kind TEXT NOT NULL, summary TEXT NOT NULL,
        decisions TEXT NOT NULL, task_id TEXT NOT NULL, state TEXT NOT NULL, evidence TEXT NOT NULL,
        actor TEXT NOT NULL, request_digest TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS outbox(
        event_id TEXT PRIMARY KEY REFERENCES events(event_id), payload TEXT NOT NULL,
        receipt TEXT, confirmed_at TEXT
    );
    """)
    return conn


def validate_id(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", value):
        raise ValueError("Use a stable 1–96 character identifier with letters, digits, dot, dash or underscore.")
    return value


def safe_list(text):
    return " ".join(text.split()).replace("|", r"\|").replace("<", "&lt;").replace(">", "&gt;")


def atomic_text(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=Path(path).parent, delete=False) as f:
        f.write(text)
        temp = f.name
    os.replace(temp, path)


def render_locked(conn, path):
    rows = conn.execute("SELECT * FROM events ORDER BY rowid").fetchall()
    for area, filename in DOCUMENTS.items():
        relevant = [r for r in rows if json.loads(r["decisions"])[area]]
        if area == "master_task_list":
            by_task = {}
            for entry in relevant:
                by_task[entry["task_id"]] = entry
            relevant = list(by_task.values())
        heading = filename[:-3].replace("_", " ").title()
        output = [f"# {heading}", "", f"Private operational register. {len(relevant)} recorded entries.", "",
                  "| Task | State | Recorded | Summary | Evidence |", "|---|---|---|---|---|"]
        for row in relevant:
            output.append("| " + " | ".join(safe_list(str(row[k])) for k in ("task_id", "state", "created_at", "summary", "evidence")) + " |")
        atomic_text(Path(path) / filename, "\n".join(output) + "\n")


def record(text, *, kind="instruction", task_id=None, event_id=None, state="pending",
           actor="owner", evidence="", overrides=None, data_dir=None):
    path = Path(data_dir or default_data())
    summary = protected_text(text.strip())
    if "[Credential-bearing entry withheld" in summary:
        raise ValueError("Restate the event without credentials.")
    if len(summary) > 24000:
        raise ValueError("Limit each event to 24,000 characters.")
    if state not in STATES or actor not in ("owner", "operator", "discernment", "runtime"):
        raise ValueError("Unknown state or actor.")
    if state == "verified" and not evidence.strip():
        raise ValueError("A verified entry requires evidence.")
    if SECRETS.search(evidence) or len(evidence) > 2000:
        raise ValueError("Evidence must be a short credential-free reference.")
    decisions = plan(summary, kind, overrides)
    event_id = validate_id(event_id or uuid.uuid4().hex)
    task_id = validate_id(task_id or (("request-" + event_id)[:96]))
    evidence = protected_text(evidence)
    request = [kind, summary, decisions, task_id, state, evidence, actor]
    digest = hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    conn = initialize(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        prior = conn.execute("SELECT request_digest FROM events WHERE event_id=?", (event_id,)).fetchone()
        if prior and prior[0] != digest:
            raise ValueError("Event ID already belongs to different input. Use a new event ID for a change.")
        if not prior:
            now = utcnow()
            values = (event_id, now, kind, summary, json.dumps(decisions), task_id, state, evidence, actor, digest)
            conn.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)", values)
            # Action labels and private content stay on disk. The chain accepts a commitment only.
            commitment = hashlib.sha256(json.dumps([event_id, now, digest]).encode()).hexdigest()
            payload = {"schema":"sapp0.governance.action.v1", "commitment":commitment}
            conn.execute("INSERT INTO outbox(event_id,payload) VALUES(?,?)", (event_id,json.dumps(payload)))
        render_locked(conn,path)
        conn.commit()
        return {"event_id":event_id, "task_id":task_id, "decisions":decisions, "recorded":not bool(prior)}
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=default_data())
    sub = parser.add_subparsers(dest="cmd", required=True)
    def from_input(p):
        group=p.add_mutually_exclusive_group(required=True)
        group.add_argument("--text")
        group.add_argument("--stdin", action="store_true")
        p.add_argument("--kind",default="instruction",choices=["instruction","action"])
        p.add_argument("--include",choices=AREAS,action="append",default=[])
        p.add_argument("--exclude",choices=AREAS,action="append",default=[])
    from_input(sub.add_parser("classify"))
    add=sub.add_parser("record")
    from_input(add)
    add.add_argument("--event-id")
    add.add_argument("--task")
    add.add_argument("--state",choices=STATES,default="pending")
    add.add_argument("--actor",choices=["owner","operator","discernment","runtime"],default="owner")
    add.add_argument("--evidence",default="")
    add.add_argument("--queue-only",action="store_true",help="Defer Cosmos submission to the outbox worker.")
    sub.add_parser("render")
    sub.add_parser("outbox")
    ack=sub.add_parser("ack")
    ack.add_argument("--event-id",required=True)
    ack.add_argument("--tx-hash",required=True)
    args=parser.parse_args()
    if args.cmd in ("classify","record"):
        text=sys.stdin.read() if args.stdin else args.text
        overrides={a:True for a in args.include}
        if set(args.include) & set(args.exclude):
            raise ValueError("Each area can have only one override.")
        overrides.update({a:False for a in args.exclude})
        if args.cmd == "classify":
            out=plan(text,args.kind,overrides)
        else:
            out=record(text,kind=args.kind,task_id=args.task,event_id=args.event_id,state=args.state,
                       actor=args.actor,evidence=args.evidence,overrides=overrides,data_dir=args.data_dir)
            if not args.queue_only:
                from ledger_sync import sync
                try:
                    out["cosmos"] = sync(args.data_dir, out["event_id"])
                except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
                    out["cosmos"] = {"status":"queued","detail":str(exc)}
    elif args.cmd == "ack":
        from ledger_sync import sync
        if not re.fullmatch(r"[A-Fa-f0-9]{64}",args.tx_hash):
            raise ValueError("Supply a 64-digit verified Cosmos transaction hash.")
        out=sync(args.data_dir,args.event_id,expected_hash=args.tx_hash)
    else:
        conn=initialize(args.data_dir)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if args.cmd == "render":
                render_locked(conn,args.data_dir)
                out={"directory":str(args.data_dir)}
            elif args.cmd == "outbox":
                out=[{"event_id":r["event_id"],"payload":json.loads(r["payload"])} for r in conn.execute(
                      "SELECT * FROM outbox WHERE receipt IS NULL ORDER BY rowid")]
            conn.commit()
        finally:
            conn.close()
    print(json.dumps(out,ensure_ascii=False,sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError,sqlite3.Error,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
