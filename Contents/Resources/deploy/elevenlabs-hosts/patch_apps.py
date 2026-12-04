"""Install narrowly scoped, reversible provider hooks into recognized app versions."""
from pathlib import Path
import ast
import hashlib
import json
import os
import tempfile

HOME=Path.home()
CLOUD=HOME/'Library/Mobile Documents/com~apple~CloudDocs/AGNG2'
ROOT=Path(__file__).resolve().parent

def shab(data):return hashlib.sha256(data).hexdigest()

def patch_one(path,kind,old_sha,payload_root,backup,commit=True):
    path=Path(path);original=path.read_bytes()
    suffix='.command' if kind=='catch-launch' else '.py'
    new=(payload_root/(kind+suffix)).read_bytes()
    actual = shab(original)
    if actual == shab(new):
        return {'path':str(path),'status':'already_installed','sha256':actual}
    approved = json.loads((payload_root.parent/'callers.json').read_text())[kind].get('previous_hook_sha256', [])
    if actual not in [old_sha,*approved]:
        raise ValueError(f'Unrecognized revision; original preserved: {path}')
    if suffix=='.py':
        ast.parse(new)
    backup=backup/shab(original)/path.name
    if commit:
        from host_voice import immutable
        immutable(backup,original)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False)as f:tmp=Path(f.name);f.write(new);f.flush();os.fsync(f.fileno())
        try:
            os.chmod(tmp,path.stat().st_mode)
            if path.read_bytes()!=original:raise ValueError('Caller changed during install')
            os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
    return dict(path=str(path),status='installed' if commit else 'compatible',
                original_sha256=actual,sha256=shab(new),backup=str(backup))
