#!/usr/bin/env python3
"""Drain the governance outbox through the bundled proof-verifying CometBFT adapter."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from intake import HERE, default_data, initialize, utcnow


def receipt(operation, payload, expected_hash=None):
    digest=payload["commitment"]
    if not re.fullmatch(r"[a-f0-9]{64}",digest):
        raise ValueError("Invalid outbox commitment.")
    completed=subprocess.run([sys.executable,str(HERE.parent/"runtime"/"ledger.py"),operation,digest],
                             text=True,capture_output=True,timeout=45)
    if completed.returncode:
        raise RuntimeError(completed.stderr.strip()[:400] or "Ledger adapter failed")
    result=json.loads(completed.stdout)
    tx_hash=hashlib.sha256(digest.encode("ascii")).hexdigest().upper()
    if result.get("digest")!=digest or result.get("tx_hash")!=tx_hash or result.get("proof")!="cometbft-merkle-ed25519":
        raise ValueError("Ledger proof did not bind the expected transaction.")
    if expected_hash and tx_hash!=expected_hash.upper():
        raise ValueError("Supplied receipt differs from independently verified transaction.")
    return tx_hash


def sync(data_dir, event_id=None, expected_hash=None, limit=None):
    conn=initialize(data_dir)
    try:
        if event_id:
            rows=conn.execute("SELECT * FROM outbox WHERE event_id=?",(event_id,)).fetchall()
            if not rows:
                raise ValueError("Unknown local action event.")
        else:
            rows=conn.execute("SELECT * FROM outbox WHERE receipt IS NULL ORDER BY rowid").fetchall()
        if limit is not None:
            if limit<1:
                raise ValueError("Limit must be positive.")
            rows=rows[:limit]
        confirmed=0
        for row in rows:
            mode="verify" if expected_hash or row["receipt"] else "submit"
            tx_hash=receipt(mode,json.loads(row["payload"]),expected_hash or row["receipt"])
            with conn:
                cur=conn.execute("UPDATE outbox SET receipt=?, confirmed_at=COALESCE(confirmed_at,?) WHERE event_id=? AND (receipt IS NULL OR receipt=?)",
                                 (tx_hash,utcnow(),row["event_id"],tx_hash))
                if cur.rowcount!=1:
                    raise ValueError("Conflicting prior transaction receipt.")
            confirmed+=1
        pending=conn.execute("SELECT COUNT(*) FROM outbox WHERE receipt IS NULL").fetchone()[0]
        return {"confirmed_this_pass":confirmed,"pending":pending}
    finally:
        conn.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir",type=Path,default=default_data())
    parser.add_argument("--event-id")
    parser.add_argument("--limit",type=int)
    args=parser.parse_args()
    try:
        print(json.dumps(sync(args.data_dir,args.event_id,limit=args.limit)))
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
