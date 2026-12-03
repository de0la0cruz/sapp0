"""Append private, redacted evidence for this Studio conversation and commit each batch digest."""
import hashlib
import json
import os
from pathlib import Path
from archive_actions import operation
from archive_chat import clean
from intake import atomic_text, classify, default_data, record

def read_json(path):
    return json.loads(path.read_text())

def compact(row):
    return json.dumps(row,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()

def follow():
    dest=default_data().parent/'history'
    if not (dest/'latest.json').is_file() or not (dest/'latest-actions.json').is_file():return
    visible=read_json(dest/'latest.json');actions=read_json(dest/'latest-actions.json')
    thread=visible['thread']
    if actions['thread']!=thread:raise ValueError('History manifests name different threads.')
    batch_dir=dest/'batches';batch_dir.mkdir(mode=0o700,exist_ok=True)
    cursor_file=batch_dir/'cursor.json'
    state=read_json(cursor_file) if cursor_file.is_file() else {'offset':min(visible['source_bytes_at_start'],actions['source_bytes_at_start']),'previous':None}
    candidates=list((Path.home()/'.codex/sessions').glob('**/rollout-*-'+thread+'.jsonl'))
    if len(candidates)!=1:return
    origin=candidates[0]; floor=state['offset']
    if origin.stat().st_size<floor:raise ValueError('Session file shrank. Cursor preserved.')
    with origin.open('rb') as f:
        f.seek(floor);entries=[];after=floor
        for _ in range(15000):
            start=f.tell();line=f.readline()
            if not line.endswith(b'\n'):break
            after=f.tell()
            if b'"response_item"' not in line[:150]:continue
            row=json.loads(line); item=row.get('payload',{}); kind=item.get('type'); base={'offset':start,'time':row.get('timestamp')}
            if kind=='message' and after>visible['source_bytes_at_start']:
                role=item.get('role')
                if role not in ('user','assistant') or (role=='assistant' and item.get('phase') not in ('commentary','final_answer','final')):continue
                body=clean('\n'.join(x['text'] for x in item.get('content',[]) if x.get('type') in ('input_text','text','output_text') and isinstance(x.get('text'),str)))
                if not body:continue
                entries.append(dict(base,role=role,text=body,decisions=classify(body,'instruction' if role=='user' else 'action')))
            elif kind in ('function_call','custom_tool_call') and after>actions['source_bytes_at_start']:
                tool,nested,decisions=operation(item);entries.append(dict(base,kind=kind,tool=tool,nested=nested,decisions=decisions))
            elif kind in ('function_call_output','custom_tool_call_output') and after>actions['source_bytes_at_start']:
                entries.append(dict(base,kind='tool return',call_commitment=hashlib.sha256(str(item.get('call_id','')).encode()).hexdigest()))
    if after==floor:return
    if entries:
        lines=b''.join(compact(r)+b'\n' for r in entries)
        value=hashlib.sha256(lines).hexdigest()
        name=f'{floor}-{after}-{value}.jsonl';path=batch_dir/name
        if not path.exists():atomic_text(path,lines.decode())
        if hashlib.sha256(path.read_bytes()).hexdigest()!=value:raise ValueError('History batch verification failed.')
        for row in entries:
            if row.get('role')=='user' and 'withheld' not in row['text'].lower() and len(row['text'])<=24000:
                record(row['text'],kind='instruction',actor='owner',event_id='chat-'+str(row['offset']),evidence='redacted history/'+name,overrides=row['decisions'])
        record(f'Session batch archived with {len(entries)} visible messages and tool records.',actor='runtime',kind='action',task_id='HISTORY',state='verified',event_id='session-'+value,evidence='private/history/batches/'+name)
        state['previous']=value
    state['offset']=after
    atomic_text(cursor_file,json.dumps(state)+'\n')
if __name__=='__main__':follow()
