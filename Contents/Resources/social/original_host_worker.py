#!/usr/bin/env python3
"""Low-priority resumable public hosting of newly verified canonical originals.

Social posting is deliberately handled only by the authorized official connector.
"""
import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

R=Path(__file__).resolve().parents[1]
STATE=R/'var/original-host-worker.json'
STOP=R/'social/original-host-worker.stop'


def status(state,**extra):
    d={'schema':'sapp0-original-host-worker-v1','pid':os.getpid(),'state':state,
       'updated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
       'host_only':True,'automatic_social_publication':False,**extra}
    fd,p=tempfile.mkstemp(prefix='.saving-',dir=STATE.parent)
    with os.fdopen(fd,'w') as f:json.dump(d,f,indent=2);f.write('\n')
    os.replace(p,STATE)


def main():
    os.nice(10)
    with (R/'social/original-host-worker.lock').open('a') as worker:
        try:fcntl.flock(worker,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        while not STOP.exists():
            # Cooperate with a foreground upload pass already in progress.
            with (R/'social/original-release.lock').open('a') as uploader:
                try:fcntl.flock(uploader,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    status('WAITING_FOR_ACTIVE_UPLOADER');time.sleep(30);continue
            status('HOSTING_VERIFIED_ORIGINALS')
            with (R/'social/original-host-worker.log').open('a') as log:
                run=subprocess.run([sys.executable,'-B',str(R/'social/release_originals.py'),'--all','--workers','3'],stdout=log,stderr=subprocess.STDOUT)
            status('WAITING_FOR_NEW_CANONICAL_ROWS' if run.returncode==0 else 'UPLOAD_PASS_REQUIRES_RECONCILIATION',last_exit_code=run.returncode)
            for _ in range(20):
                if STOP.exists():break
                time.sleep(30)
        status('STOPPED')


if __name__=='__main__':main()
