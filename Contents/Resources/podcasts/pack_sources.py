"""Package verified production text, provenance, and the frozen source ledger with the app."""
import hashlib
import json
from pathlib import Path
from produce import BASE, INDEX_HASH, ROOT, atomic

target=ROOT/'sources'
def capture(ref):
    source=Path(ref['path'])
    value=source.read_bytes()
    key=hashlib.sha256(value).hexdigest()
    if key!=ref['sha256']:
        raise ValueError(f"Canonical source changed: {source}")
    copy=target/'objects'/key
    if copy.exists():
        if hashlib.sha256(copy.read_bytes()).hexdigest()!=key:
            raise ValueError(f"Bundled source conflict: {copy}")
    else:atomic(copy,value)
    return value
canonical=BASE/'READINESS_001_333.v4.json'
frozen=canonical.read_bytes()
if hashlib.sha256(frozen).hexdigest()!=INDEX_HASH:raise ValueError('Index changed')
for row in json.loads(frozen)['records']:
    ready=json.loads(capture(row['receipt']))
    for ref in [ready['spoken_original'],ready['spoken_english'],ready['record']['transcript']]:
        capture(ref)
atomic(target/canonical.name,frozen)
print('Archived and verified all 333 receipts, essays, original and English spoken streams.')
