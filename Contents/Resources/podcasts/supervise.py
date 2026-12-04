"""Keep one producer active through interruptions and ordinary login restarts."""
import fcntl
import json
import os
import subprocess
import sys
import time
from inference import services
from pathlib import Path

root=Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent))
from narration_policy import NarrationPolicyError, require_generation_provider
def progress():
    try:return json.loads((root/'status.json').read_bytes())
    except (OSError, ValueError):return {}
def active():
    marker=root/'.worker.lock'
    if not marker.exists():return False
    with marker.open('rb') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return True
    return False

def main():
    try:
        require_generation_provider('piper', 'local')
    except NarrationPolicyError as exc:
        print(json.dumps({'state': 'HELD_BY_OWNER_PROVIDER_POLICY', 'reason': str(exc)}), flush=True)
        return 0
    marker=Path.home()/'Library/Application Support/Sapp0/podcast-runtime/supervisor.lock'
    print('Starting the podcast login supervisor.',flush=True)
    with marker.open('a+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 0
        waiting=False
        while True:
            if active():
                if not waiting:
                    print("The production worker is active. Monitoring its lock.",flush=True)
                    waiting=True
                time.sleep(15)
                continue
            waiting=False
            snapshot=progress()
            if snapshot.get("verified_pairs")==333 and not snapshot.get("errors"):
                proof=Path.home()/"Library/Application Support/Sapp0/podcast-runtime/completed-catalog-audit.json"
                if not proof.is_file():
                    result=subprocess.run([sys.executable,"-B",str(root/'audit_catalog.py')],cwd=root)
                    if result.returncode:
                        return result.returncode
                recognizer=proof.parent/"asr-venv/bin/python"
                if recognizer.is_file() and not (root/"evidence/spoken-catalog-complete.json").is_file():
                    return subprocess.run([str(recognizer),"-B",str(root/"audit_spoken_catalog.py")],cwd=root).returncode
                return 0
            with services():
                env=dict(os.environ,SAPP0_EDITORIAL_PORT="11652",SAPP0_REVIEW_PORT="11653")
                ret=subprocess.run([sys.executable,"-B",str(root/'produce.py'),"--jobs","5"],cwd=root,env=env).returncode
            if ret:
                print("Production will retry the remaining episodes in five minutes.",flush=True)
                time.sleep(300)
            else:
                time.sleep(2)

if __name__=='__main__':
    raise SystemExit(main())
