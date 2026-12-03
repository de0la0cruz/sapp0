"""Independent local Llama reviewer for newly filed owner instructions."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from intake import default_data, initialize, record, atomic_text
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from steer import classify_request, MODEL

def review_once():
    directory=default_data()
    proofs=directory/'decisions';proofs.mkdir(exist_ok=True,mode=0o700)
    with initialize(directory) as db:
        rows=db.execute("""SELECT e.event_id,e.summary,e.task_id,e.request_digest FROM events e
                           WHERE e.kind='instruction' AND e.actor='owner' AND
                           (e.event_id LIKE 'chat-%' OR length(e.event_id)=32 OR e.event_id='sapp0-expanded-scope')
                           AND NOT EXISTS (SELECT 1 FROM events r WHERE r.event_id='discern-'||e.request_digest)
                           ORDER BY e.rowid LIMIT 4""").fetchall()
    for r in rows:
        key=r['request_digest'];target=proofs/(key+'.json')
        if target.is_file():result=json.loads(target.read_text())
        else:
            judgment=classify_request(r['summary'])
            result={'model':MODEL,'task':r['task_id'],'event_id':r['event_id'],'request_digest':key,'decisions':judgment}
            atomic_text(target,json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        if result['event_id']!=r['event_id'] or result['request_digest']!=key:raise ValueError('Stored review does not match request.')
        record('Local Llama reviewed the routing of instruction '+r['event_id']+'.',kind='action',actor='discernment',state='verified',task_id=r['task_id'],event_id='discern-'+key,evidence='decisions/'+target.name,overrides=result['decisions'])

def work():
    import fcntl
    d=default_data();d.mkdir(exist_ok=True,parents=True)
    handle=(d/'discern.lock').open('a')
    try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    while True:
        try:
            review_once()
        except Exception as error:
            print('Discernment waiting:',str(error)[:400],file=sys.stderr,flush=True)
        time.sleep(20)
if __name__=='__main__':work()
